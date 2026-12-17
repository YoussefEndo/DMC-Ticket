import { test, expect, type Page } from '@playwright/test';
import path from 'path';

const ADMIN_USER = process.env.E2E_ADMIN_USER;
const ADMIN_PASS = process.env.E2E_ADMIN_PASS;
const DEMANDEUR_USER = process.env.E2E_DEMANDEUR_USER;
const DEMANDEUR_PASS = process.env.E2E_DEMANDEUR_PASS;
const DEMANDEUR_B_USER = process.env.E2E_DEMANDEUR_B_USER;
const DEMANDEUR_B_PASS = process.env.E2E_DEMANDEUR_B_PASS;
const API = process.env.E2E_API_URL ?? 'http://localhost:8012/api/v1';

function required(name: string, value: string | undefined): string {
  if (!value) throw new Error(`Missing env var: ${name}`);
  return value;
}

const adminUser = () => required('E2E_ADMIN_USER', ADMIN_USER);
const adminPass = () => required('E2E_ADMIN_PASS', ADMIN_PASS);
const demUser = () => required('E2E_DEMANDEUR_USER', DEMANDEUR_USER);
const demPass = () => required('E2E_DEMANDEUR_PASS', DEMANDEUR_PASS);
const demBUser = () => required('E2E_DEMANDEUR_B_USER', DEMANDEUR_B_USER);
const demBPass = () => required('E2E_DEMANDEUR_B_PASS', DEMANDEUR_B_PASS);

async function login(page: Page, username: string, password: string) {
  await page.goto('/login');
  await page.getByLabel("Nom d'utilisateur").fill(username);
  await page.getByLabel('Mot de passe', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Se connecter' }).click();
}

async function logout(page: Page) {
  await page.getByRole('button', { name: 'Se déconnecter' }).click();
  await expect(page).toHaveURL(/\/login/);
}

test.describe.serial('Phase 06.2.1 - E2E', () => {
  let ticketNumber = '';
  let ticketUrl = '';
  let ticketId = '';
  let attachmentId = '';

  test('Auth: invalid login, admin login, requester login, route protection, logout invalidates session', async ({ page }) => {
    await login(page, demUser(), 'wrong-password-123');
    await expect(page.getByText('Identifiants invalides.')).toBeVisible();

    await page.getByLabel('Mot de passe', { exact: true }).fill(demPass());
    await page.getByRole('button', { name: 'Se connecter' }).click();
    await expect(page).toHaveURL(/\/demandeur/);
    await expect(page.getByRole('heading', { name: 'Tableau de bord' })).toBeVisible();

    await page.goto('/admin');
    await expect(page).toHaveURL(/\/demandeur/);

    await logout(page);
    await page.goto('/tickets');
    await expect(page).toHaveURL(/\/login/);

    await login(page, adminUser(), adminPass());
    await expect(page).toHaveURL(/\/admin/);
    await expect(page.getByRole('heading', { name: 'Tableau de bord' })).toBeVisible();
  });

  test('Requester: create ticket, list, detail, edit in NOUVEAU', async ({ page }) => {
    await login(page, demUser(), demPass());
    await expect(page).toHaveURL(/\/demandeur/);
    await page.getByRole('link', { name: 'Nouveau ticket' }).click();
    await expect(page).toHaveURL(/\/tickets\/new/);

    const incidentStart = new Date(Date.now() - 60 * 60 * 1000);
    const pad = (value: number) => String(value).padStart(2, '0');
    const localDateTime = `${incidentStart.getFullYear()}-${pad(incidentStart.getMonth() + 1)}-${pad(incidentStart.getDate())}T${pad(incidentStart.getHours())}:${pad(incidentStart.getMinutes())}`;
    await page.getByLabel(/Date\/Heure de début de l'anomalie/).fill(localDateTime);
    await page.getByLabel(/ID Machine/).fill('1301T');
    await page.getByLabel(/ID Moule/).fill('5917');
    await page.getByPlaceholder('Ex. 409350203NTN').first().fill('409350203NTN');
    await page.getByLabel(/Type de demande/).selectOption('MISSING_DECLARATION');
    await page.getByLabel(/Description détaillée/).fill('Ticket créé par test Playwright.');
    await page.getByRole('button', { name: 'Soumettre la demande' }).click();

    await expect(page).toHaveURL(/\/tickets\/.+/);
    await expect(page.getByText('Ticket créé avec succès.')).toBeVisible();
    ticketUrl = page.url().split('?')[0];
    ticketId = ticketUrl.split('/').pop() || '';
    ticketNumber = (await page.locator('h1').first().textContent())?.trim() ?? '';
    expect(ticketNumber).toMatch(/^DMC-/);

    await page.goto('/tickets');
    await expect(page.getByText(ticketNumber)).toBeVisible();

    await page.goto(ticketUrl);
    await expect(page.getByText('Ticket créé par test Playwright.')).toBeVisible();
    await page.getByRole('button', { name: 'Modifier' }).click();
    await page.getByLabel(/Description détaillée/).fill('Ticket E2E modifié par test Playwright.');
    await page.getByRole('button', { name: 'Enregistrer' }).click();
    await expect(page.getByText('Ticket mis à jour.')).toBeVisible();
    await expect(page.getByText('Ticket E2E modifié par test Playwright.')).toBeVisible();
  });

  test('Attachments: invalid upload rejected, valid upload, download', async ({ page }) => {
    await login(page, demUser(), demPass());
    await expect(page).toHaveURL(/\/demandeur/);
    await page.goto(ticketUrl);

    const invalidPath = path.resolve(__dirname, 'fixtures/invalid.txt');
    const validPath = path.resolve(__dirname, 'fixtures/valid.png');
    const uploadInput = page.locator('input[type="file"]');

    await uploadInput.setInputFiles(invalidPath);
    await expect(page.getByText(/image|format|invalide|prise en charge|MIME/i).first()).toBeVisible();

    await uploadInput.setInputFiles(validPath);
    await expect(page.getByText('Pièce jointe ajoutée.')).toBeVisible();
    await expect(page.getByText('valid.png')).toBeVisible();

    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Télécharger' }).first().click(),
    ]);
    expect(download.suggestedFilename()).toContain('valid');

    // capture attachment id via API for IDOR test
    const list = await page.request.get(`${API}/tickets/${ticketId}/attachments`);
    expect(list.status()).toBe(200);
    const body = await list.json();
    attachmentId = body.items[0].id;
    expect(attachmentId).toBeTruthy();
  });

  test('IDOR: requester B cannot access requester A ticket or attachment', async ({ page }) => {
    await login(page, demBUser(), demBPass());
    await expect(page).toHaveURL(/\/demandeur/);
    const ticketRes = await page.request.get(`${API}/tickets/${ticketId}`);
    expect(ticketRes.status()).toBe(404);
    const attRes = await page.request.get(`${API}/tickets/${ticketId}/attachments`);
    expect([403, 404]).toContain(attRes.status());
    const dlRes = await page.request.get(`${API}/tickets/${ticketId}/attachments/${attachmentId}/download`);
    expect([403, 404]).toContain(dlRes.status());
  });

  test('Security: CSRF missing/invalid rejected, unauthenticated rejected, requester cannot access assignable users', async ({ page }) => {
    await login(page, demUser(), demPass());
    await expect(page).toHaveURL(/\/demandeur/);

    // requester cannot access assignable users
    const assignRes = await page.request.get(`${API}/users/assignable`);
    expect(assignRes.status()).toBe(403);

    // CSRF missing
    const noCsrf = await page.request.post(`${API}/tickets/${ticketId}/comments`, {
      data: { content: 'test', is_internal: false },
    });
    expect(noCsrf.status()).toBe(403);

    // invalid CSRF
    const badCsrf = await page.request.post(`${API}/tickets/${ticketId}/comments`, {
      data: { content: 'test', is_internal: false },
      headers: { 'X-CSRF-Token': 'invalid-token' },
    });
    expect(badCsrf.status()).toBe(403);

    // unauthenticated (fresh context, no cookies)
    const browser = page.context().browser();
    if (!browser) throw new Error('No browser');
    const anonContext = await browser.newContext();
    const meRes = await anonContext.request.get(`${API}/auth/me`);
    expect([401, 403]).toContain(meRes.status());
    await anonContext.close();
  });

  test('Admin workflow: transitions, rejection reason required, closure blocked on rejected evidence', async ({ page }) => {
    await login(page, adminUser(), adminPass());
    await expect(page).toHaveURL(/\/admin/);

    const adminTicketUrl = `/admin/tickets/${ticketId}`;
    await page.goto(adminTicketUrl);
    await expect(page.getByRole('heading', { name: ticketNumber })).toBeVisible();

    await page.getByLabel('Changer le statut').selectOption('EN_COURS');
    await page.getByRole('button', { name: 'Appliquer' }).click();
    await expect(page.getByText('Statut mis à jour.')).toBeVisible();

    await page.getByLabel('Changer le statut').selectOption('EN_ATTENTE_VALIDATION');
    await page.getByRole('button', { name: 'Appliquer' }).click();
    await expect(page.getByText('Statut mis à jour.')).toBeVisible();

    await page.goto('/admin/validations');
    await expect(page.getByRole('heading', { name: 'Validation des captures' })).toBeVisible();
    await expect(page.getByText(ticketNumber)).toBeVisible();

    await page.getByRole('button', { name: 'Rejeter' }).first().click();
    await page.getByRole('button', { name: 'Confirmer le rejet' }).click();
    await expect(page.getByText('Le motif de rejet est obligatoire.')).toBeVisible();
    await page.getByPlaceholder('Expliquez pourquoi la capture est rejetée...').fill('Capture floue E2E');
    await page.getByRole('button', { name: 'Confirmer le rejet' }).click();
    await expect(page.getByText('Capture rejetée.')).toBeVisible();

    await page.goto(adminTicketUrl);
    await expect(page.getByText('Analyse et résolution')).toHaveCount(0);
    await page.getByLabel('Changer le statut').selectOption('CLOTURE');
    await expect(page.getByText('Captures approuvées : 0')).toBeVisible();
    await expect(page.getByText('Captures en attente : 0')).toBeVisible();
    await expect(page.getByText('Captures rejetées : 1')).toBeVisible();
    await expect(page.getByText('Clôture bloquée : aucune capture approuvée.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Appliquer' })).toBeDisabled();

    await page.getByLabel('Type de demande').selectOption('NEW_MOLD_VALIDATION');
    await page.getByRole('button', { name: 'Enregistrer le type' }).click();
    await expect(page.getByText('Type de demande mis à jour.')).toBeVisible();
    await expect(page.getByLabel('Type de demande')).toHaveValue('NEW_MOLD_VALIDATION');
  });

  test('Requester sees rejection reason and uploads replacement', async ({ page }) => {
    await login(page, demUser(), demPass());
    await expect(page).toHaveURL(/\/demandeur/);
    await page.goto(ticketUrl);
    await expect(page.getByRole('heading', { name: "Capture d'écran requise" })).toBeVisible();
    await expect(page.getByText(/ajouter au moins une capture/i)).toBeVisible();
    await expect(page.getByText('Rejetée').first()).toBeVisible();
    await expect(page.getByText(/Motif du rejet : Capture floue E2E/i).first()).toBeVisible();

    const validPath = path.resolve(__dirname, 'fixtures/valid2.png');
    await page.locator('input[type="file"]').setInputFiles(validPath);
    await expect(page.getByText('Pièce jointe ajoutée.')).toBeVisible();
  });

  test('Admin approves replacement, assigns ticket, closes ticket', async ({ page }) => {
    await login(page, adminUser(), adminPass());
    await expect(page).toHaveURL(/\/admin/);
    const adminTicketUrl = `/admin/tickets/${ticketId}`;
    await page.goto(adminTicketUrl);

    await expect(page.getByText('Assignation')).toBeVisible();
    const assignSelect = page.getByLabel('Assignation');
    await expect(assignSelect.locator('option')).not.toHaveCount(1);
    await assignSelect.selectOption({ index: 1 });
    await page.getByRole('button', { name: /Enregistrer l/ }).click();
    await expect(page.getByText('Assignation mise à jour.')).toBeVisible();

    await page.getByRole('button', { name: 'Approuver' }).first().click();
    await expect(page.getByText('Capture validée.')).toBeVisible();

    await page.getByLabel('Changer le statut').selectOption('CLOTURE');
    await expect(page.getByText('Captures approuvées : 1')).toBeVisible();
    await expect(page.getByText('Captures en attente : 0')).toBeVisible();
    await expect(page.getByText('Captures rejetées : 1')).toBeVisible();
    await expect(page.getByText(/Éligible : au moins une capture est approuvée/)).toBeVisible();
    await page.getByRole('button', { name: 'Appliquer' }).click();
    await expect(page.getByText('Statut mis à jour.')).toBeVisible();
    await expect(page.getByText('Clôturé').first()).toBeVisible();
  });

  test('Security: internal comments hidden from requester', async ({ page }) => {
    await login(page, adminUser(), adminPass());
    await expect(page).toHaveURL(/\/admin/);
    await page.goto(`/admin/tickets/${ticketId}`);
    await page.getByLabel('Ajouter un commentaire').fill('Note interne E2E');
    await page.getByLabel('Commentaire interne (visible uniquement par les administrateurs)').check();
    await page.getByRole('button', { name: 'Envoyer' }).click();
    await expect(page.getByText('Note interne E2E')).toBeVisible();

    await logout(page);
    await login(page, demUser(), demPass());
    await page.goto(ticketUrl);
    await expect(page.getByText('Note interne E2E')).toHaveCount(0);
  });
});
