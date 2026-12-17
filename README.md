# DMC Ticket Management

Plateforme interne de gestion des tickets DMC : demandes, déclarations, traitement,
reclassement, validation par captures d'écran et suivi.

**État : Phase 06 — Frontend tickets / pièces jointes / validation.** Le socle (Phase 01),
le modèle de données (Phase 02), l'authentification locale / LDAP avec rôles (Phase 03),
l'API métier des tickets (Phase 04), le stockage/validation des pièces jointes (Phase 05)
et les écrans frontend demandeur/administrateur (Phase 06) sont en place. L'interface est
en français.

Le workflow est volontairement simplifié : déclaration demandeur → assignation
administrateur → `EN_COURS` → `EN_ATTENTE_VALIDATION` → capture(s) du demandeur →
approbation/rejet administrateur → clôture `CLOTURE`. Les étapes et endpoints
historiques d'investigation, de validation production et de résolution finale ont été
retirés de l'API et de l'interface ; les colonnes correspondantes restent uniquement en
base pour compatibilité, sans migration.

## Stack

- **Frontend** : Next.js 16 (App Router, `src/`), TypeScript strict, Tailwind CSS 4,
  shadcn/ui, Lucide React. Port 3000.
- **Backend** : Python 3.14, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2. Port 8000.
- **Base** : PostgreSQL 16 (Docker Compose), UUID, timestamps UTC.
- **Stockage** : disque local (`storage/uploads`), métadonnées en base.
- **Sécurité** : Argon2id, JWT HS256 en cookie HTTP-only, protection CSRF, LDAPS.

## Démarrage

### 1. Configuration

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env.local
```

Remplacer `POSTGRES_PASSWORD` et `JWT_SECRET_KEY` dans `.env`, puis reporter le même mot de
passe dans `DATABASE_URL`. Le secret JWT doit contenir **au moins 32 caractères** et ne pas
être une valeur d'exemple. Générer un secret :

```bash
openssl rand -hex 32
```

`NEXT_PUBLIC_API_URL` dans `frontend/.env.local` doit pointer vers l'API, préfixe
`/api/v1` inclus (`http://localhost:8000/api/v1` par défaut).

### 2. PostgreSQL

```bash
docker compose up -d postgres
docker compose ps
```

Le port hôte par défaut est **5433** (le conteneur expose 5432) afin d'éviter les conflits
avec une installation PostgreSQL existante. Modifier `POSTGRES_PORT` et `DATABASE_URL`
ensemble si nécessaire.

### 3. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Santé : <http://localhost:8000/api/v1/health>
- Documentation OpenAPI : <http://localhost:8000/docs>

Si le port 8000 est déjà utilisé, lancer `uvicorn ... --port 8010` et adapter
`NEXT_PUBLIC_API_URL` dans `frontend/.env.local`.

### 4. Compte local initial

L'application ne crée aucun compte administrateur par défaut. Créer un compte local avec
le mot de passe saisi de manière interactive (12 caractères minimum) :

```bash
cd backend
source .venv/bin/activate
python -m app.db.create_user \
  --username admin.local \
  --email admin.local@dmc.local \
  --full-name "Administrateur DMC" \
  --role ADMINISTRATEUR
```

Le mot de passe est haché avec Argon2id et n'est jamais stocké en clair ni journalisé.

### 5. Frontend

```bash
cd frontend
npm install
npm run dev
```

- Application : <http://localhost:3000>
- Connexion : <http://localhost:3000/login>

### Vérifications

```bash
curl http://localhost:8000/api/v1/health
docker compose exec postgres psql -U dmc_user -d dmc_ticket_db -c "SELECT 1;"
cd backend && .venv/bin/alembic check
cd backend && .venv/bin/pytest
cd frontend && npm run lint
cd frontend && npm run build
```

Les tests créent et suppriment automatiquement une base isolée `dmc_ticket_db_test`
(dérivée de `DATABASE_URL`, suffixe `_test`). La base de développement n'est jamais
réinitialisée ou supprimée. Les tests LDAP utilisent un fournisseur simulé : aucun test
ne contacte un contrôleur de domaine réel.

## Authentification et rôles (Phase 03)

### Fournisseurs

Le fournisseur est choisi à partir du compte local enregistré :

- **LOCAL** : authentification uniquement avec le mot de passe Argon2id local. Un compte
  local et son rôle ne sont jamais modifiés par Active Directory.
- **LDAP** : authentification uniquement auprès d'Active Directory en LDAPS. Le nom
  complet, l'email et le rôle sont resynchronisés à chaque connexion. Le statut
  `is_active` local reste administré par DMC et n'est jamais écrasé par l'annuaire.
- **Nom inconnu** : si Active Directory est configuré, une authentification AD est tentée,
  puis un compte `LDAP` est créé localement à partir des attributs AD. L'email AD est
  obligatoire pour cette création. Sans configuration LDAP, la tentative est refusée.

Un compte local désactivé est refusé même avec un mot de passe valide. Un compte LDAP
désactivé est refusé sans interroger Active Directory. Les échecs sont génériques
(`401`) afin de ne pas révéler l'existence d'un compte ; une indisponibilité de
l'annuaire renvoie `503`.

### Active Directory et rôles

- Connexion **LDAPS uniquement** (`LDAP_USE_SSL=true`), certificat vérifié avec
  `CERT_REQUIRED` et, si fourni, l'autorité `LDAP_CA_CERT_PATH`.
- Double liaison : compte de service pour rechercher l'utilisateur et ses groupes, puis
  liaison avec le DN de l'utilisateur pour valider son mot de passe.
- Le compte est recherché par `sAMAccountName` sous `LDAP_BASE_DN`. Les attributs
  `mail`, `displayName` / `cn`, `userAccountControl` et `memberOf` sont lus.
- Le drapeau AD `ACCOUNTDISABLE` (`0x0002`) refuse les comptes désactivés.
- Les groupes AD sont **la seule source des rôles** : `LDAP_GROUP_DEMANDEUR_DN` donne
  `DEMANDEUR`, `LDAP_GROUP_ADMINISTRATEUR_DN` donne `ADMINISTRATEUR`. Les DN sont
  comparés sans tenir compte de la casse.
- Aucun groupe correspondant ou présence dans les deux groupes : connexion refusée
  (`401`). Aucun rôle administrateur n'est attribué par défaut.
- Les adhésions sont réévaluées à **chaque connexion** ; aucun cache de groupe.

### Groupes imbriqués

`LDAP_NESTED_GROUPS_ENABLED=true` active la résolution récursive via la règle de
correspondance AD `1.2.840.113556.1.4.1941`, appliquée sous `LDAP_GROUP_SEARCH_BASE` :

- `LDAP_GROUP_SEARCH_BASE` est obligatoire et doit couvrir tous les groupes concernés.
- La règle de correspondance doit être supportée par le contrôleur de domaine.
- `memberOf` ne reflète pas l'adhésion via le **groupe primaire** AD
  (`primaryGroupID`) ; cette appartenance n'est pas résolue.
- Les cas inter-domaines / inter-forêts ne sont pas garantis par cette recherche.
- En cas d'échec de la recherche de groupes, la connexion est refusée (fail closed).

La résolution récursive est donc optionnelle et doit être validée contre l'annuaire réel
avant activation en production.

### Session et protections

- JWT signé avec un algorithme explicite (`JWT_ALGORITHM`, HS256 par défaut), claims
  `sub`, `sv`, `jti`, `iat`, `exp`, `iss`, `aud`. Durée par défaut : **15 minutes**
  (`ACCESS_TOKEN_EXPIRE_MINUTES`, 1 à 60).
- Le jeton est stocké dans le cookie `dmc_access_token` : `HttpOnly`, `SameSite` =
  `COOKIE_SAMESITE` (`lax` ou `strict`), `Secure` automatiquement en production.
- Un cookie non HTTP-only `dmc_csrf_token` est associé au jeton. Les requêtes sensibles
  (`POST /auth/logout`, puis les futures mutations) doivent renvoyer sa valeur dans
  l'en-tête `X-CSRF-Token` (double-submit cookie).
- `POST /auth/login` et `POST /auth/logout` vérifient l'en-tête `Origin` lorsqu'il est
  présent contre `FRONTEND_ORIGIN` (liste séparée par des virgules acceptée).
- `POST /auth/logout` incrémente `users.session_version`, ce qui invalide **tous** les
  jetons déjà émis pour le compte, puis efface les cookies.
- Aucun jeton n'est stocké dans `localStorage` ou `sessionStorage`.
- Lorsque LDAP est désactivé, les noms inconnus subissent une vérification Argon2 factice
  pour limiter les écarts de temps de réponse.

### Endpoints

| Méthode | Chemin | Description |
| --- | --- | --- |
| `POST` | `/api/v1/auth/login` | Authentifie un compte local ou AD, pose les cookies et retourne l'utilisateur + le jeton CSRF. |
| `POST` | `/api/v1/auth/logout` | Révoque les sessions du compte, efface les cookies. CSRF et origine requis. |
| `GET` | `/api/v1/auth/me` | Retourne le compte authentifié (sans données sensibles). |

Les dépendances réutilisables `get_current_user` et `require_role(...)` sont disponibles
pour protéger les futurs endpoints métier. Le rôle est toujours revérifié côté serveur.

### Interface

- `/login` : page de connexion française, affichage / masquage du mot de passe, état de
  chargement, messages d'erreur, redirection selon le rôle.
- `/` : redirige vers `/login`, `/admin` ou `/demandeur` selon la session.
- `(protected)/admin` : layout et tableau de bord réservés aux `ADMINISTRATEUR`.
- `(protected)/demandeur` : layout et tableau de bord réservés aux `DEMANDEUR`.
- La session est lue côté serveur via `/auth/me` en transmettant les cookies. Les gardes
  de route sont une aide à la navigation ; l'API reste l'autorité.
- La déconnexion utilise le jeton CSRF du cookie et les composants existants.

### Variables d'environnement

| Variable | Rôle |
| --- | --- |
| `JWT_SECRET_KEY` | Secret de signature, 32 caractères minimum, valeur d'exemple refusée. |
| `JWT_ALGORITHM` | `HS256`, `HS384` ou `HS512`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Durée de vie du jeton, 15 par défaut (1–60). |
| `COOKIE_SAMESITE` | `lax` ou `strict`. |
| `FRONTEND_ORIGIN` | Origine(s) autorisée(s), séparées par des virgules. |
| `LDAP_SERVER` | Hôte LDAPS ; vide = LDAP désactivé. |
| `LDAP_PORT` | Port LDAPS, 636 par défaut. |
| `LDAP_BASE_DN` | Base de recherche des comptes. |
| `LDAP_BIND_DN` / `LDAP_BIND_PASSWORD` | Compte de service en lecture. |
| `LDAP_USE_SSL` | Doit rester `true` : seule la liaison LDAPS est permise. |
| `LDAP_CA_CERT_PATH` | Autorité de certification optionnelle (PEM). |
| `LDAP_GROUP_SEARCH_BASE` | Base de recherche des groupes, requise pour les groupes imbriqués. |
| `LDAP_GROUP_DEMANDEUR_DN` | DN complet du groupe `DEMANDEUR`. |
| `LDAP_GROUP_ADMINISTRATEUR_DN` | DN complet du groupe `ADMINISTRATEUR`. |
| `LDAP_GROUP_MEMBERSHIP_ATTRIBUTE` | Attribut d'adhésion, `memberOf` par défaut. |
| `LDAP_NESTED_GROUPS_ENABLED` | Active la résolution récursive des groupes. |

En production, définir `ENVIRONMENT=production` (cookies `Secure`, documentation OpenAPI
désactivée) et servir l'application en HTTPS.

## Tickets (Phase 04)

Toutes les routes ci-dessous exigent une session authentifiée (cookie JWT). Les mutations
(`POST`, `PATCH`) exigent en plus le jeton CSRF (`X-CSRF-Token`). Un demandeur ne voit et
ne manipule que ses propres tickets ; un administrateur voit tous les tickets. Un ticket
inaccessible à un demandeur renvoie `404` afin de ne pas révéler son existence.

### Endpoints

| Méthode | Chemin | Rôle | Succès | Description |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/tickets` | `DEMANDEUR` | `201` | Crée un ticket `NOUVEAU`, numéro `DMC-000001` généré par la séquence, demandeur imposé, historique `TICKET_CREATED`. |
| `GET` | `/api/v1/tickets` | authentifié | `200` | Liste paginée (`items`, `total`, `page`, `page_size`, `total_pages`). Demandeur : ses tickets uniquement. |
| `GET` | `/api/v1/tickets/{ticket_id}` | propriétaire ou admin | `200` | Détail avec demandeur, assigné, statut, type de demande, dates, six champs de déclaration DMC, métadonnées de pièces jointes et commentaires visibles. |
| `PATCH` | `/api/v1/tickets/{ticket_id}` | propriétaire ou admin | `200` | Modification partielle. Champs autorisés distincts selon le rôle ; tout champ inconnu ou protégé est refusé (`422`). |
| `POST` | `/api/v1/tickets/{ticket_id}/cancel` | propriétaire ou admin | `204` | Annulation depuis un statut autorisé ; passe le ticket au statut terminal existant `CLOTURE` et enregistre `TICKET_CANCELLED`. |
| `PATCH` | `/api/v1/tickets/{ticket_id}/status` | `ADMINISTRATEUR` | `200` | Transition de statut explicite avec historique `STATUS_CHANGED` atomique ; la clôture ajoute `TICKET_CLOSED`. |
| `GET` | `/api/v1/tickets/{ticket_id}/comments` | propriétaire ou admin | `200` | Commentaires du ticket ; les commentaires internes sont masqués aux demandeurs. |
| `POST` | `/api/v1/tickets/{ticket_id}/comments` | propriétaire ou admin | `201` | Ajoute un commentaire ; auteur imposé à l'utilisateur courant, `is_internal` réservé aux administrateurs. |
| `GET` | `/api/v1/tickets/{ticket_id}/history` | propriétaire ou admin | `200` | Historique en lecture seule ; aucune route de modification ou suppression. |
| `GET` | `/api/v1/tickets/{ticket_id}/attachments` | propriétaire ou admin | `200` | Liste des captures (métadonnées + dernier statut de validation visible). |
| `POST` | `/api/v1/tickets/{ticket_id}/attachments` | propriétaire ou admin | `201` | Téléversement d'une capture d'écran (`PNG`, `JPEG`, `WEBP`), taille maximale configurée. |
| `GET` | `/api/v1/tickets/{ticket_id}/attachments/{attachment_id}/download` | propriétaire ou admin | `200` | Téléchargement sécurisé avec en-têtes `nosniff`/`sandbox`. |
| `DELETE` | `/api/v1/tickets/{ticket_id}/attachments/{attachment_id}` | propriétaire ou admin | `204` | Suppression d'une capture non approuvée, selon le statut du ticket. |
| `GET` | `/api/v1/tickets/{ticket_id}/validations` | `ADMINISTRATEUR` | `200` | Décisions de validation des captures du ticket. |
| `POST` | `/api/v1/tickets/{ticket_id}/attachments/{attachment_id}/validate` | `ADMINISTRATEUR` | `201` | Approuve une capture. |
| `POST` | `/api/v1/tickets/{ticket_id}/attachments/{attachment_id}/reject` | `ADMINISTRATEUR` | `201` | Rejette une capture avec motif obligatoire. |

Les endpoints historiques `PATCH/POST /api/v1/tickets/{ticket_id}/investigation`,
`POST /api/v1/tickets/{ticket_id}/production-validation` et
`POST /api/v1/tickets/{ticket_id}/final-resolution` n'existent plus et répondent `404`.

Paramètres de liste : `page` (≥ 1, défaut 1), `page_size` (1–100, défaut 20), filtres
`status` (dont `EN_ATTENTE_VALIDATION`, libellé « En attente de validation »),
`machine_id`, `mold_id`, `reference`, `created_from`, `created_to`, `incident_from`,
`incident_to`, `search` (numéro, description, machine et moule, jokers SQL échappés),
tri `sort_by` limité à `created_at`, `updated_at`, `ticket_number`, `status` et
`sort_order` (`asc` ou `desc`). Le filtre legacy `production_validation_status` a été
retiré et est refusé (`422`) sur la liste et le tableau de bord.

### Règles métier

- **Création** : réservée aux `DEMANDEUR`. Le formulaire transmet exactement les six
  champs de déclaration DMC UAP1 : `incident_start_datetime`, `machine_id`, `mold_id`,
  `references_to_declare`, `description` (obligatoires) et `error_message` (optionnel).
  Les champs internes (titre, catégorie, UAP, source, complétude) sont dérivés côté
  serveur. `incident_start_datetime` ne peut pas être dans le futur ; machine et moule
  sont normalisés en majuscules ; les références sont nettoyées et dédupliquées.
  Limites : machine/moule 50, référence 120, description 20 000, commentaire 5 000
  caractères. Tout champ legacy/inconnu est refusé (`422`).
- **Type de demande** : `incident_type` classe la demande (`ERRONEOUS_DECLARATION`,
  `MISSING_DECLARATION`, `NEW_MOLD_VALIDATION`, `OTHER`). Le demandeur le sélectionne à la
  création (le frontend le rend obligatoire et préremplit le modèle de description) ;
  l'API l'accepte de façon optionnelle pour compatibilité. Seul l'administrateur peut le
  reclasser ensuite sur un ticket non clôturé via `PATCH /api/v1/tickets/{ticket_id}` ;
  le demandeur ne peut pas le modifier après création (`422`). Chaque reclassification
  est tracée dans l'historique `TICKET_UPDATED`.
- **Modification** : le demandeur peut modifier les six champs de déclaration de son
  ticket au statut `NOUVEAU` ; l'administrateur peut modifier ces six champs, reclasser
  `incident_type` et gérer `assigned_to` (administrateur actif uniquement, ou `null` pour
  désassigner) sur un ticket non clôturé (`NOUVEAU`, `EN_COURS`,
  `EN_ATTENTE_VALIDATION`). Il ne peut pas toucher `status`, `requester_id`,
  `ticket_number` ou `id`. Les cinq champs obligatoires ne peuvent pas être mis à `null` ;
  `error_message` peut être effacé. Les champs legacy, dont `root_cause` et
  `corrective_action`, sont absents des réponses et refusés (`422`).
- **Workflow** : strictement linéaire et sans retour arrière :
  `NOUVEAU → EN_COURS → EN_ATTENTE_VALIDATION → CLOTURE`. `CLOTURE` est terminal. Une
  transition vers le même statut ou hors de ce graphe est refusée (`400`). Seul un
  administrateur peut changer le statut. La clôture depuis `EN_ATTENTE_VALIDATION` exige
  au moins une capture `APPROVED` et aucune capture en attente ; des captures rejetées
  sont tolérées dès lors qu'au moins une capture est approuvée. Sinon la réponse est
  `422` avec un message explicite. La clôture enregistre `STATUS_CHANGED` puis
  `TICKET_CLOSED` (identifiants et nombre de captures approuvées), sans renseigner de
  champ legacy de résolution finale.
- **Réponses ticket** : les champs legacy `root_cause`, `corrective_action`,
  `production_restart_confirmed_at`, `production_validation_status`,
  `production_validation_comment` et `final_resolution_confirmed_at` ne sont plus exposés
  par l'API ni par les types frontend ; les colonnes DB restent en place sans migration.
- **Annulation** : aucun nouveau statut n'a été ajouté au schéma. L'annulation utilise le
  statut terminal existant `CLOTURE` avec l'action d'historique distincte
  `TICKET_CANCELLED` (ancien statut et `CLOTURE` enregistrés). Demandeur : ses tickets en
  `NOUVEAU` ou `EN_COURS`. Administrateur : tout ticket actif (`NOUVEAU`, `EN_COURS`,
  `EN_ATTENTE_VALIDATION`). Refusée depuis `CLOTURE` (`400`).
- **Commentaires** : contenu non vide, 5 000 caractères maximum. L'auteur est toujours
  l'utilisateur authentifié ; un demandeur ne peut pas créer de commentaire interne
  (`403`) et ne voit jamais les commentaires internes existants.
- **Historique** : actions `TICKET_CREATED`, `TICKET_UPDATED`, `ASSIGNMENT_CHANGED`,
  `STATUS_CHANGED`, `TICKET_CANCELLED`, `TICKET_CLOSED`, `ATTACHMENT_UPLOADED`,
  `ATTACHMENT_DELETED`, `ATTACHMENT_VALIDATED`, `ATTACHMENT_REJECTED`. Les modifications
  de champs sont stockées en JSON (anciennes et nouvelles valeurs), les changements de
  statut/assignation en valeurs texte. Chaque opération ticket + historique est validée
  dans la même transaction ; les mutations verrouillent la ligne du ticket
  (`SELECT ... FOR UPDATE`). Les listes et détails utilisent le chargement anticipé pour
  éviter les requêtes N+1.
- **Date/heure** : horodatages fournis par PostgreSQL en `timestamptz` et historiques
  créés en UTC. `created_from`/`created_to` acceptent l'ISO 8601 ; une plage inversée
  renvoie `400`.

### Ambiguïtés et limites documentées

- Aucun statut d'annulation dédié n'existe dans le schéma Phase 02 et aucun nouveau
  statut n'est introduit. Le choix minimal consiste donc à clôturer le ticket avec
  `CLOTURE` tout en conservant une action d'historique `TICKET_CANCELLED` distincte.
- La transition `EN_ATTENTE_VALIDATION → CLOTURE` est refusée en `422` tant qu'aucune
  capture n'est approuvée ou qu'une capture reste en attente d'examen.
- L'assignation est limitée aux administrateurs actifs, faute de rôle technicien dédié.
- Les réponses d'erreur utilisent `400` pour une règle métier/transition invalide,
  `401` non authentifié, `403` rôle/CSRF refusé, `404` ticket introuvable ou inaccessible,
  `422` validation de schéma, refus de clôture pour preuves insuffisantes ou champ/filtre
  legacy supprimé, et `500` pour une erreur inattendue.

Aucune migration supplémentaire n'a été nécessaire en Phase 04 : le schéma reste en
`0002_user_session_version`.

## Structure

```
dmc-ticket-management/
├── frontend/                      # Next.js indépendant
│   └── src/
│       ├── app/
│       │   ├── (protected)/       # layouts admin / demandeur protégés
│       │   ├── login/             # page de connexion
│       │   └── page.tsx           # redirection selon la session
│       ├── components/auth/       # formulaire de connexion
│       ├── components/layout/     # shell, déconnexion, chargement
│       ├── components/ui/         # shadcn/ui
│       └── lib/                   # session serveur, CSRF, types, config
├── backend/
│   ├── app/
│   │   ├── api/v1/                # routeurs REST (santé, authentification, tickets)
│   │   ├── auth/                  # fournisseurs LOCAL/LDAP, mapping des rôles
│   │   ├── core/                  # configuration, base, sécurité
│   │   ├── db/                    # seed, création de compte local
│   │   ├── models/                # modèles SQLAlchemy 2
│   │   ├── schemas/               # schémas Pydantic (auth, tickets)
│   │   ├── services/              # logique métier et transactions (tickets)
│   │   ├── repositories/          # accès aux données (tickets, commentaires, historique)
│   │   ├── permissions/           # rôles et autorisations (tickets)
│   │   └── main.py
│   ├── alembic/versions/          # 0001 schéma initial, 0002 session_version
│   ├── tests/                     # base isolée, rollback, LDAP simulé
│   └── requirements.txt
├── storage/uploads/               # fichiers locaux (ignorés par git)
├── docker-compose.yml             # PostgreSQL uniquement
├── .env.example
└── README.md
```

## Décisions de référence

- **Rôles** : `DEMANDEUR`, `ADMINISTRATEUR`. Autorisations contrôlées côté backend.
- **Numérotation** : `DMC-000001`, `DMC-000002`, … générée par la séquence PostgreSQL
  `ticket_number_seq` (sûre en concurrence).
- **Catégories** : désactivation logique, jamais de suppression définitive.
- **Workflow** : `NOUVEAU → EN_COURS → EN_ATTENTE_VALIDATION → CLOTURE`, strictement
  linéaire ; `CLOTURE` est terminal. L'annulation réutilise `CLOTURE` avec l'action
  `TICKET_CANCELLED`, sans nouveau statut.
- **Validation** : seuls les administrateurs approuvent ou rejettent les captures (motif
  obligatoire au rejet). La clôture exige au moins une capture approuvée et aucune capture
  en attente ; les captures rejetées sont conservées et leur historique est visible.
- **Commentaires internes** : jamais exposés aux demandeurs.
- **Historique** : conservé, non modifiable.
- **Pièces jointes** : fichiers sur disque local, métadonnées en PostgreSQL.
- **Authentification** : comptes locaux Argon2id, Active Directory en LDAPS, JWT court en
  cookie HTTP-only, CSRF, révocation par `session_version`. Aucun mot de passe AD n'est
  stocké en base.
- **Règles métier** : configurables et imposées par le backend.
- **Base** : clés primaires UUID, contraintes de clés étrangères, index, timestamps UTC.

## Base de données (Phase 02)

Migration initiale `0001_initial_schema` : `users`, `categories`, `production_lines`,
`tickets`, `attachments`, `comments`, `ticket_history`, `ticket_validations`.

- Clés primaires UUID, horodatages `timestamptz` UTC, clés étrangères `RESTRICT`.
- Index sur `ticket_number`, `status`, `category_id`, `requester_id` et `created_at`.
- Numéro de ticket généré par la séquence `ticket_number_seq`.
- Catégories désactivées logiquement, jamais supprimées lorsqu'elles sont référencées.
- Seed idempotent : `python -m app.db.seed` insère les trois catégories initiales.
- Les métadonnées de pièces jointes sont en base ; les fichiers restent dans
  `storage/uploads`.
- `attachment_type` et `ticket_history.action` sont des chaînes contrôlées par les
  services métier ; leurs valeurs ne sont pas figées en Phase 02.

Migration `0002_user_session_version` : ajout de `users.session_version`, utilisé pour
révoquer tous les jetons d'un compte lors de la déconnexion.

La Phase 04 n'a nécessité aucune modification de schéma : les tables, index, contraintes
et migrations restent inchangés.

## Frontend tickets (Phase 06)

Routes principales (protégées par session + rôle côté serveur) :

- Demandeur : `/demandeur` (tableau de bord), `/tickets` (mes tickets), `/tickets/new` (création), `/tickets/[id]` (détail/commentaires/pièces jointes/historique).
- Administrateur : `/admin` (tableau de bord), `/admin/tickets`, `/admin/tickets/[id]`, `/admin/validations`.

Fonctionnalités livrées :

- Shell authentifié (navigation rôle, mobile, déconnexion, utilisateur courant).
- Liste tickets avec recherche, filtres (statut dont « En attente de validation », machine, moule, référence, dates anomalie), tri, pagination.
- Création ticket UAP1 (six champs de déclaration + sélection du type de demande, validation formulaire, erreurs backend).
- Détail ticket admin : informations, six champs de déclaration, type de demande avec reclassement administrateur, assignation, changement de statut, annulation, pièces jointes avec Approuver/Rejeter, commentaires et historique. Les sections « Analyse et résolution », « Validation de la production » et « Résolution finale » ont été supprimées.
- Contrôle de clôture admin : résumé Approuvées / En attente / Rejetées, éligibilité affichée et bouton désactivé si aucune capture approuvée ou si une capture est en attente ; le backend impose la même règle en `422`.
- Détail demandeur : bannière lors du statut `EN_ATTENTE_VALIDATION` demandant au moins une capture d'écran du résultat de l'intervention, accès direct à l'upload, statut de revue et motif de rejet visibles ; une capture rejetée peut être remplacée par une nouvelle capture sans supprimer les anciennes.
- Pièces jointes : ajout (multipart, session + CSRF), liste, téléchargement sécurisé, suppression selon règles backend, affichage des décisions.
- Validation admin (`/admin/validations`) : tickets `EN_ATTENTE_VALIDATION`, captures associées, approbation/rejet (motif obligatoire au rejet), rafraîchissement après décision, sans vocabulaire de validation production.
- Workflow : transitions de statut admin via API, contrôle de clôture côté client et serveur, événement d'historique `TICKET_CLOSED`, messages d'erreur backend affichés.

## Hors périmètre actuel

- Notifications email.
- Gestion des catégories/utilisateurs (écrans d'administration).
- Profil utilisateur dédié.
- Drag-and-drop avancé / progression d'upload XHR.
- Notifications temps réel.
