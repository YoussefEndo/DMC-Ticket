# Contexte projet — DMC Ticket Management

Document de référence pour poursuivre le développement sans reconstruire le contexte.
Dernière mise à jour : simplification du workflow tickets (suppression investigation /
validation production / résolution finale).

## 1. Objectif

Application interne DMC de gestion de tickets industriels : déclaration d'anomalies,
suivi, traitement, validation par captures d'écran et historique. L'interface utilisateur
est entièrement en français.

Périmètre livré :

- **Phase 01** : socle Next.js / FastAPI / PostgreSQL, design system, santé API.
- **Phase 02** : modèles SQLAlchemy, migration initiale, seed des catégories, tests isolés.
- **Phase 03** : authentification locale et Active Directory, RBAC, sessions sécurisées,
  page de connexion et espaces protégés.
- **Phase 04** : API CRUD des tickets, règles métier et workflow, permissions par rôle et
  propriété, commentaires, historique d'audit et tests associés.
- **Phase 05** : pièces jointes (stockage disque local, upload/download/suppression), validations
  de captures, garde-fous de clôture et tests associés.
- **Phase 06** : frontend tickets (shell rôle-aware, dashboards, listes/filtres/pagination,
  création, détail, commentaires/historique, pièces jointes, validation admin, workflow).

Simplification du workflow : le parcours cible est déclaration demandeur → assignation
administrateur → `EN_COURS` → `EN_ATTENTE_VALIDATION` → capture(s) demandeur →
approbation/rejet administrateur → clôture `CLOTURE`. Les sections et endpoints
d'investigation, de validation production et de résolution finale ont été retirés de
l'API et du frontend ; les colonnes DB correspondantes sont conservées sans migration
pour compatibilité et ne sont plus exposées par l'API.

Les endpoints de référence `GET /api/v1/categories` et `GET /api/v1/production-lines`
ont été retirés : le formulaire de déclaration DMC UAP1 collecte les six champs de
déclaration ainsi que le type de demande (`incident_type`), et le serveur dérive la
catégorie interne. Le type de demande peut être reclassé par un administrateur.

Hors périmètre à ce stade : notifications email, écrans de gestion des catégories/utilisateurs,
profil utilisateur dédié, drag-and-drop avancé/progression XHR, notifications temps réel.

## 2. Architecture

```
Navigateur
  │  HTTPS / cookies
  ▼
Next.js 16 (port 3000) ── fetch serveur /auth/me, fetch client /auth/login|logout
  │
  ▼
FastAPI (port 8000, préfixe /api/v1)
  ├── app/auth/         fournisseurs LOCAL et LDAP, service de provisioning
  ├── app/core/         configuration, base, Argon2/JWT/cookies/CSRF
  ├── app/api/          dépendances et endpoints (auth, tickets)
  ├── app/models/       SQLAlchemy 2
  ├── app/schemas/      schémas Pydantic (auth, tickets)
  ├── app/services/     règles métier et transactions des tickets
  ├── app/repositories/ accès SQL tickets, commentaires, historique
  ├── app/permissions/  autorisations tickets par rôle et propriété
  └── app/db/           seed et création de compte local
  │
  ├── PostgreSQL 16 (Docker, port hôte 5433)
  └── Active Directory en LDAPS (optionnel)
```

- Frontend et backend sont deux applications indépendantes.
- Les cookies étant posés sur l'origine de l'API, le frontend utilise
  `NEXT_PUBLIC_API_URL` ; en développement, l'API doit autoriser l'origine du frontend
  via `FRONTEND_ORIGIN`.
- `credentials: "include"` est nécessaire pour les appels navigateur authentifiés.
- Les appels serveur Next.js transmettent explicitement l'en-tête `cookie`.

## 3. Modèle de données

Huit tables, clés primaires UUID, horodatages UTC (`timestamptz`), clés étrangères
`RESTRICT`, index ciblés.

| Table | Rôle |
| --- | --- |
| `users` | Comptes locaux et LDAP, rôle, activation, `session_version`. |
| `categories` | Référentiel des catégories, désactivation logique. |
| `production_lines` | Lignes de production, activation logique. |
| `tickets` | Tickets, numéro `DMC-000001`, statut, demandeur, assignation. |
| `attachments` | Métadonnées des fichiers, chemin disque, type, taille. |
| `comments` | Commentaires, drapeau `is_internal`. |
| `ticket_history` | Historique immuable des actions. |
| `ticket_validations` | Validation des captures, statut et validateur. |

Points importants :

- `ticket_number` est généré par la séquence PostgreSQL `ticket_number_seq`.
- Statuts : `NOUVEAU`, `EN_COURS`, `EN_ATTENTE_VALIDATION`, `CLOTURE`. Aucun statut
  d'annulation dédié n'est ajouté en Phase 04.
- Validations : `PENDING`, `APPROVED`, `REJECTED`, contrainte unique
  `(ticket_id, attachment_id)`.
- Fournisseurs : `LOCAL`, `LDAP`. Rôles : `DEMANDEUR`, `ADMINISTRATEUR`.
- `users.password_hash` est nul pour les comptes LDAP.
- `users.session_version` est incrémenté à la déconnexion pour révoquer les jetons.
- Colonnes legacy conservées en base uniquement (`root_cause`, `corrective_action`,
  `production_restart_confirmed_at`, `production_validation_status`,
  `production_validation_comment`, `final_resolution_confirmed_at`) : aucune migration,
  aucun renommage, aucune suppression, et aucun de ces champs n'est exposé par l'API.

Migrations :

- `0001_initial_schema` : schéma initial complet.
- `0002_user_session_version` : ajout de `users.session_version`.
- Phase 04 : aucune migration ni modification de schéma ; la base reste en `0002`.

## 4. Authentification et RBAC

### 4.1 Sélection du fournisseur

Le compte local (`users.username`, comparaison insensible à la casse) détermine le
fournisseur :

| Situation locale | Comportement |
| --- | --- |
| Compte `LOCAL` | Vérification Argon2id locale uniquement. Le rôle local n'est jamais modifié par LDAP. |
| Compte `LDAP` actif | Authentification AD, puis synchronisation `full_name`, `email`, `role`. `is_active` n'est pas modifié. |
| Compte `LDAP` inactif | Refus immédiat, sans appel AD. |
| Nom inconnu, LDAP configuré | Authentification AD, puis création d'un compte `LDAP` (email AD obligatoire). |
| Nom inconnu, LDAP absent | Vérification Argon2 factice puis refus générique. |

Un compte `LOCAL` existant ne peut jamais être converti en compte LDAP par une connexion.
Les conflits d'unicité lors du provisioning ou de la synchronisation sont refusés.

### 4.2 Active Directory

- **LDAPS obligatoire** : `LDAP_USE_SSL=true`, sinon l'application refuse de démarrer si
  `LDAP_SERVER` est défini. `ssl.CERT_REQUIRED`, CA personnalisée optionnelle.
- **Double liaison** : bind de service pour rechercher le compte et les groupes, puis bind
  avec le DN utilisateur pour vérifier le mot de passe. Le mot de passe AD n'est jamais
  stocké ni journalisé.
- Recherche sous `LDAP_BASE_DN` avec `(&(objectClass=user)(sAMAccountName=...))`.
- Attributs : `sAMAccountName`, `mail`, `displayName`, `cn`, `userAccountControl`,
  `memberOf` (ou `LDAP_GROUP_MEMBERSHIP_ATTRIBUTE`).
- Compte désactivé : bit `ACCOUNTDISABLE` (`0x0002`) de `userAccountControl`.
- Groupes : DNs complets et configurables. Un seul rôle autorisé :
  - membre `LDAP_GROUP_ADMINISTRATEUR_DN` → `ADMINISTRATEUR` ;
  - membre `LDAP_GROUP_DEMANDEUR_DN` → `DEMANDEUR` ;
  - aucun groupe → refus ;
  - les deux groupes → refus ;
  - configuration absente ou invalide → indisponibilité / refus.
- Les adhésions sont recalculées à chaque connexion, sans cache.
- Les DN sont normalisés (casse et espaces) avant comparaison.

### 4.3 Groupes imbriqués

Option `LDAP_NESTED_GROUPS_ENABLED` (désactivée par défaut). Si activée :

- `LDAP_GROUP_SEARCH_BASE` devient obligatoire ;
- recherche des groupes avec la règle de correspondance AD
  `1.2.840.113556.1.4.1941` ;
- toute erreur de recherche refuse la connexion.

Limites documentées :

- l'adhésion via le groupe primaire AD (`primaryGroupID`) n'apparaît pas dans `memberOf`
  et n'est pas résolue ;
- les groupes doivent tous être couverts par `LDAP_GROUP_SEARCH_BASE` ;
- les scénarios inter-domaines / inter-forêts ne sont pas garantis ;
- le contrôleur de domaine doit supporter la règle de correspondance.

### 4.4 Erreurs et propagation

| Cas | Réponse API |
| --- | --- |
| Identifiants invalides, compte inconnu, compte désactivé, groupe absent ou conflit | `401` générique |
| Origine refusée, CSRF invalide | `403` |
| Annuaire indisponible, bind de service refusé, configuration LDAP inexploitable | `503` |
| Jeton absent, invalide, expiré, compte inactif ou `session_version` différente | `401` |
| Rôle insuffisant sur un endpoint protégé | `403` |

Les exceptions métier internes ne sont pas exposées au client.

### 4.5 Sessions, cookies et CSRF

- JWT signé avec l'algorithme explicite de `JWT_ALGORITHM` (HS256 par défaut).
- Claims requis : `sub` (UUID utilisateur), `sv` (`session_version`), `jti`, `iat`,
  `exp`, `iss` (`dmc-ticket-management`), `aud` (`dmc-api`).
- Durée : `ACCESS_TOKEN_EXPIRE_MINUTES`, 15 minutes par défaut, bornée à 60.
- Cookie d'accès `dmc_access_token` : `HttpOnly`, `SameSite` configurable, `Secure`
  seulement si `ENVIRONMENT=production`, `Path=/`.
- Cookie CSRF `dmc_csrf_token` : lisible par le JavaScript du frontend.
- Double-submit : la valeur du cookie doit être renvoyée dans `X-CSRF-Token`.
- `POST /auth/login` et `POST /auth/logout` contrôlent `Origin` lorsqu'il est fourni.
- `POST /auth/logout` incrémente `users.session_version`, invalide tous les jetons du
  compte, puis supprime les deux cookies.
- Aucun stockage de jeton dans `localStorage` / `sessionStorage`.
- Lorsque LDAP est désactivé, les noms inconnus subissent une vérification Argon2 factice.

### 4.6 Dépendances réutilisables

- `get_current_user` : lit le cookie, décode le JWT, recharge l'utilisateur et vérifie
  `is_active` + `session_version`.
- `require_role(*roles)` : renvoie `403` si le rôle courant n'est pas autorisé.
- `require_csrf` : à monter sur toute mutation future.
- `verify_request_origin` : contrôle d'origine.
- `get_auth_service` : injection du service avec le fournisseur LDAP éventuel.
- `get_ticket_service` : injection du service métier tickets avec la session SQLAlchemy.
- Toutes les mutations de tickets montent `require_csrf` en plus de l'authentification.

## 5. API

Préfixe : `/api/v1`.

| Méthode | Chemin | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | publique | Santé de l'API. |
| `POST` | `/auth/login` | publique + origine | Corps `{username, password}` ; retourne `{user, csrf_token}` et pose les cookies. |
| `POST` | `/auth/logout` | cookie + CSRF + origine | `204`, révoque les sessions et efface les cookies. |
| `GET` | `/auth/me` | cookie | Retourne `UserRead` : `id`, `username`, `full_name`, `email`, `role`, `auth_provider`. |

La documentation OpenAPI est disponible sur `/docs` hors production.

### 5.1 Tickets (Phase 04)

| Méthode | Chemin | Accès | Description |
| --- | --- | --- | --- |
| `POST` | `/tickets` | `DEMANDEUR` | Création : statut `NOUVEAU`, demandeur courant imposé, numéro séquence, audit `TICKET_CREATED`. |
| `GET` | `/tickets` | authentifié | Liste paginée et filtrée en SQL ; demandeur limité à ses tickets, admin voit tout. |
| `GET` | `/tickets/{id}` | propriétaire ou admin | Détail avec relations, pièces jointes (métadonnées) et commentaires visibles. |
| `PATCH` | `/tickets/{id}` | propriétaire ou admin | Schémas partiels distincts, champs autorisés par rôle, rejet des champs protégés. |
| `POST` | `/tickets/{id}/cancel` | propriétaire ou admin | Annulation depuis un statut autorisé, cible `CLOTURE`, audit `TICKET_CANCELLED`, `204`. |
| `PATCH` | `/tickets/{id}/status` | `ADMINISTRATEUR` | Transition linéaire explicite, audit `STATUS_CHANGED` ; clôture avec `TICKET_CLOSED`. |
| `GET` | `/tickets/{id}/comments` | propriétaire ou admin | Commentaires ; internes masqués aux demandeurs. |
| `POST` | `/tickets/{id}/comments` | propriétaire ou admin | Auteur imposé, commentaire interne réservé aux administrateurs. |
| `GET` | `/tickets/{id}/history` | propriétaire ou admin | Historique en lecture seule. |
| `GET` | `/tickets/{id}/attachments` | propriétaire ou admin | Liste des captures et dernier statut de validation. |
| `POST` | `/tickets/{id}/attachments` | propriétaire ou admin | Téléversement d'une capture d'écran. |
| `GET` | `/tickets/{id}/attachments/{attachment_id}/download` | propriétaire ou admin | Téléchargement sécurisé. |
| `DELETE` | `/tickets/{id}/attachments/{attachment_id}` | propriétaire ou admin | Suppression d'une capture non approuvée selon le statut. |
| `GET` | `/tickets/{id}/validations` | `ADMINISTRATEUR` | Décisions de validation des captures. |
| `POST` | `/tickets/{id}/attachments/{attachment_id}/validate` | `ADMINISTRATEUR` | Approuve une capture. |
| `POST` | `/tickets/{id}/attachments/{attachment_id}/reject` | `ADMINISTRATEUR` | Rejette une capture avec motif obligatoire. |

Les endpoints historiques `PATCH/POST /tickets/{id}/investigation`,
`POST /tickets/{id}/production-validation` et `POST /tickets/{id}/final-resolution` sont
supprimés et répondent `404`.

Règles et garanties :

- **Accès** : filtrage de propriété dans les requêtes (`requester_id` en SQL) ; un ticket
  d'un autre demandeur renvoie `404`. Rôle admin vérifié côté route et service.
- **Validation** : création limitée aux six champs de déclaration DMC UAP1 et au type de
  demande optionnel (`incident_type`)
  (`incident_start_datetime`, `machine_id`, `mold_id`, `references_to_declare`,
  `description` obligatoires ; `error_message` optionnel), date de début non future,
  assignation à un administrateur actif ou `null`, longueurs machine/moule 50 /
  référence 120 / description 20 000 / commentaire 5 000, UUID et dates invalides en
  `422`, champs legacy refusés en `422`.
- **Liste** : `page` ≥ 1, `page_size` 1–100 (défaut 20), filtres `status` (dont
  `EN_ATTENTE_VALIDATION`, libellé « En attente de validation »), `machine_id`, `mold_id`,
  `reference`, `created_from`, `created_to`, `incident_from`, `incident_to`, `search`
  échappant les jokers SQL ; tri limité par liste blanche (`created_at`, `updated_at`,
  `ticket_number`, `status`), ordre `asc`/`desc`. Le filtre legacy
  `production_validation_status` est retiré et refusé en `422` (liste et dashboard).
- **Type de demande** : `incident_type` (`ERRONEOUS_DECLARATION`,
  `MISSING_DECLARATION`, `NEW_MOLD_VALIDATION`, `OTHER`) est renseigné à la création
  (optionnel côté API, requis dans le formulaire frontend) puis reclassable uniquement par
  un administrateur sur un ticket non clôturé via `PATCH /tickets/{id}`. Le demandeur ne
  peut pas modifier ce champ (`422`). Chaque changement est tracé en `TICKET_UPDATED`.
- **Modification** : demandeur limité à ses tickets `NOUVEAU` et aux six champs de
  déclaration DMC. Admin peut modifier ces six champs, reclasser `incident_type` et gérer
  `assigned_to` sur un ticket actif. Champs inconnus, legacy (`root_cause`,
  `corrective_action`, etc.) ou protégés (`status`, `requester_id`, `ticket_number`, `id`,
  etc.) refusés en `422`.
- **Workflow** : `NOUVEAU → EN_COURS → EN_ATTENTE_VALIDATION → CLOTURE` uniquement, sans
  retour arrière ni même statut (`400`). `CLOTURE` terminal. La clôture depuis
  `EN_ATTENTE_VALIDATION` exige au moins une capture `APPROVED` et aucune capture en
  attente ; des captures `REJECTED` sont acceptées à condition qu'au moins une capture
  soit approuvée. Sinon réponse `422` explicite. La clôture enregistre `STATUS_CHANGED`
  puis `TICKET_CLOSED` (identifiants et nombre de captures approuvées) et ne touche pas
  aux champs legacy (`final_resolution_confirmed_at` reste `null`).
- **Annulation** : aucun nouveau statut. Le ticket passe au statut existant `CLOTURE` avec
  l'action distincte `TICKET_CANCELLED` (ancien statut → `CLOTURE`). Demandeur : tickets
  personnels `NOUVEAU` ou `EN_COURS`. Admin : tickets actifs (`NOUVEAU`, `EN_COURS`,
  `EN_ATTENTE_VALIDATION`). Refus depuis `CLOTURE`.
- **Commentaires** : auteur forcé à l'utilisateur courant ; `is_internal=true` interdit
  aux demandeurs (`403`) ; les commentaires internes ne sont jamais retournés aux
  demandeurs.
- **Réponses** : les champs legacy (`root_cause`, `corrective_action`,
  `production_restart_confirmed_at`, `production_validation_status`,
  `production_validation_comment`, `final_resolution_confirmed_at`) sont retirés de
  `TicketRead` et de tous les schémas API ; toute soumission de `root_cause` ou
  `corrective_action` renvoie `422`.
- **Historique** : actions `TICKET_CREATED`, `TICKET_UPDATED`, `ASSIGNMENT_CHANGED`,
  `STATUS_CHANGED`, `TICKET_CANCELLED`, `TICKET_CLOSED`, `ATTACHMENT_UPLOADED`,
  `ATTACHMENT_DELETED`, `ATTACHMENT_VALIDATED`, `ATTACHMENT_REJECTED` ; lecture seule,
  aucune route de mutation.
- **Transactions et performance** : mutations avec verrou de ligne (`SELECT ... FOR
  UPDATE`) et commit/rollback atomique ticket + historique ; listes/détails avec
  `joinedload`/`selectinload` pour éviter les N+1 ; pagination et filtres en SQL.
- **Sécurité** : toutes les mutations exigent le CSRF ; réponses sans hash de mot de
  passe ni chemin/nom stocké de pièce jointe.
- **Clôture** : une capture rejetée est conservée avec son motif et son historique ; le
  demandeur peut ajouter une nouvelle capture sans supprimer les précédentes.

## 6. Frontend

Routes :

| Route | Accès | Contenu |
| --- | --- | --- |
| `/login` | publique | Formulaire français, affichage/masquage du mot de passe, chargement, erreurs. Redirige un utilisateur déjà connecté vers son espace. |
| `/` | publique | Redirection vers `/login`, `/admin` ou `/demandeur`. |
| `/admin` | `ADMINISTRATEUR` | Tableau de bord (KPI « En attente de validation » basé sur le statut réel), accès tickets et validations. |
| `/admin/tickets`, `/admin/tickets/[id]` | `ADMINISTRATEUR` | Liste filtrée, détail ticket, type de demande avec reclassement, assignation, statut, pièces jointes, commentaires, historique, contrôle d'éligibilité à la clôture. |
| `/admin/validations` | `ADMINISTRATEUR` | Tickets `EN_ATTENTE_VALIDATION`, captures associées, Approuver/Rejeter avec motif obligatoire. |
| `/demandeur` | `DEMANDEUR` | Tableau de bord demandeur (libellé « En attente de validation »). |
| `/tickets`, `/tickets/new`, `/tickets/[id]` | `DEMANDEUR` | Mes tickets, création six champs + type de demande, détail avec bannière de demande de capture en `EN_ATTENTE_VALIDATION`, upload direct, statut de revue et motif de rejet. |

Fichiers clés :

- `src/lib/auth.ts` : `getCurrentUser()` côté serveur (fetch `/auth/me`, cookie transmis,
  résultat mis en cache par requête) et `requirePageUser(role)`.
- `src/lib/csrf.ts` : lecture du cookie `dmc_csrf_token`.
- `src/lib/auth-types.ts` : types, libellés, `homePathForRole`.
- `src/components/auth/login-form.tsx` : formulaire client.
- `src/components/layout/app-shell.tsx` : sidebar, en-tête, profil, déconnexion.
- `src/components/layout/logout-button.tsx` : logout avec `X-CSRF-Token`.
- `src/app/(protected)/layout.tsx` : layout authentifié global.
- `src/app/(protected)/admin/layout.tsx` et `demandeur/layout.tsx` : gardes de rôle.

Les gardes Next.js sont une commodité d'interface. L'API vérifie toujours le JWT et le
rôle ; aucune confiance n'est accordée au rendu client.

## 7. Variables d'environnement

Fichier racine `.env` (API) :

| Variable | Défaut / obligation |
| --- | --- |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` | PostgreSQL local. |
| `DATABASE_URL` | URL SQLAlchemy `postgresql+psycopg://...`. |
| `ENVIRONMENT` | `development` ; `production` active les cookies `Secure` et coupe `/docs`. |
| `DEBUG` | `false`. |
| `API_V1_PREFIX` | `/api/v1`. |
| `FRONTEND_ORIGIN` | `http://localhost:3000`, plusieurs origines possibles séparées par des virgules. |
| `STORAGE_DIR` | `storage/uploads`. |
| `JWT_SECRET_KEY` | **obligatoire**, ≥ 32 caractères, placeholder refusé. |
| `JWT_ALGORITHM` | `HS256` (ou HS384/HS512). |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` (1–60). |
| `COOKIE_SAMESITE` | `lax` ou `strict`. |
| `LDAP_SERVER` | vide = LDAP désactivé. |
| `LDAP_PORT` | `636`. |
| `LDAP_BASE_DN` | base de recherche des utilisateurs. |
| `LDAP_BIND_DN`, `LDAP_BIND_PASSWORD` | compte de service. |
| `LDAP_USE_SSL` | doit rester `true`. |
| `LDAP_CA_CERT_PATH` | optionnel, fichier PEM. |
| `LDAP_GROUP_SEARCH_BASE` | requis si groupes imbriqués. |
| `LDAP_GROUP_DEMANDEUR_DN`, `LDAP_GROUP_ADMINISTRATEUR_DN` | DN complets des groupes. |
| `LDAP_GROUP_MEMBERSHIP_ATTRIBUTE` | `memberOf`. |
| `LDAP_NESTED_GROUPS_ENABLED` | `false` par défaut. |

Frontend `frontend/.env.local` :

| Variable | Rôle |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | URL complète de l'API avec `/api/v1`. |

Ne jamais versionner `.env` ni `.env.local`.

## 8. Tests et vérifications

- Base de test isolée `dmc_ticket_db_test`, dérivée de `DATABASE_URL`.
- Création/suppression automatiques par la fixture de session ; rollback par test.
- La base de développement `dmc_ticket_db` n'est jamais réinitialisée.
- Les tests d'authentification LDAP utilisent un faux fournisseur au niveau du service :
  aucun accès réseau à l'AD.
- Les tests couvrent : comptes locaux, Argon2, désactivation, LDAP et mapping des rôles,
  groupes manquants/conflits, indisponibilité, JWT, cookies, CSRF, révocation, création
  de compte local, santé, modèles, migrations, seed et concurrence.
- Phase 04 ajoute des tests API isolés (base `_test`, rollback par test, aucun accès AD) :
  création, listes/filtres/tri/pagination, détail, IDOR et `404`, mises à jour
  demandeur/admin, champs protégés, transitions valides/invalides, annulation, CSRF,
  commentaires publics/internes, historique en lecture seule, bornes de validation,
  rollback atomique et absence de N+1.
- Simplification workflow : tests du parcours complet avec `TICKET_CLOSED`, restrictions
  de clôture (aucune approuvée, en attente, uniquement rejetées, 1 approuvée + 1 rejetée,
  1 approuvée + 1 en attente, plusieurs approuvées), endpoints legacy `404`, champs legacy
  absents/refusés `422`, filtre `production_validation_status` refusé, capture rejetée
  conservée avec motif et historique. Spec E2E `frontend/e2e/phase06.spec.ts` alignée sur
  le contrôle d'éligibilité UI et la bannière demandeur.

Derniers résultats connus (simplification workflow) :

- `backend/.venv/bin/python -m pytest -q` : **137 tests réussis**.
- `frontend/npm run lint` : aucune erreur.
- `frontend/npx tsc --noEmit` : aucune erreur.
- `frontend/npm run build` : compilation réussie.
- Aucune migration ajoutée (`seed.py` inchangé, colonnes legacy conservées).

Commandes :

```bash
cd backend
.venv/bin/pytest -q
.venv/bin/alembic upgrade head
.venv/bin/alembic check
.venv/bin/python -m app.db.seed
.venv/bin/python -m app.db.create_user --help

cd ../frontend
npm run lint
npm run build
npm run dev
```

## 9. Contraintes opérationnelles

- **Ne jamais supprimer ou recréer la base de développement** `dmc_ticket_db` sans
  instruction explicite.
- Les tests doivent rester isolés et utiliser `dmc_ticket_db_test`.
- **Ne jamais contacter l'AD de production depuis les tests** ; utiliser des simulations.
- En production : HTTPS obligatoire, `ENVIRONMENT=production`, secret JWT fort, CA LDAPS
  valide, `COOKIE_SAMESITE` adapté au déploiement.
- Le compte de service AD doit pouvoir lire les utilisateurs et les groupes nécessaires.
- Créer les comptes locaux avec `python -m app.db.create_user` ; aucun mot de passe en
  clair dans les fichiers ou les commandes shell.
- Les rôles AD priment pour les comptes LDAP ; les rôles locaux ne sont jamais écrasés.
- Aucun administrateur par défaut n'est créé.

## 10. Conventions et prochaines étapes

- Python : typage explicite, SQLAlchemy 2, Pydantic v2, services testables, messages
  utilisateur en français.
- Frontend : App Router, TypeScript strict, composants serveur par défaut, client
  uniquement pour les interactions, réutiliser les tokens et composants existants.
- Toute mutation future doit monter `require_csrf` et une dépendance de rôle explicite.
- Toute évolution du workflow doit préserver la règle de clôture backend (`422` si
  aucune capture approuvée ou capture en attente) et l'événement `TICKET_CLOSED`.

## 11. Points de vigilance

- FastAPI 0.168 utilise des routeurs inclus de manière paresseuse : `app.routes` peut ne
  pas lister les chemins avant le démarrage, mais les endpoints fonctionnent.
- Les cookies `Secure` ne sont pas posés en développement HTTP ; ne pas en déduire un
  défaut de sécurité.
- Toute modification de `users` doit rester compatible avec `session_version` et la
  révocation des jetons.
- Toute évolution des groupes AD doit conserver le comportement fail closed.
- Le fallback de provisioning LDAP exige un email AD ; un compte sans `mail` est refusé.
- L'annulation réutilise `CLOTURE` car aucun statut dédié n'existe ; l'action
  `TICKET_CANCELLED` distingue l'annulation d'une clôture normale. Ne pas ajouter de
  statut sans migration et validation explicite.
- Ne pas réintroduire les endpoints/fields investigation, validation production ou
  résolution finale ; les colonnes DB legacy ne doivent pas être supprimées sans
  migration explicite. Le contrôle de clôture doit rester appliqué côté backend.
