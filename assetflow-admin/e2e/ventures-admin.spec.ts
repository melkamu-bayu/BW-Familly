import { expect, test } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

test.describe.configure({ mode: 'serial' });

const typeName = `Coffee Export ${uid()}`;
const ventureName = `E2E Farm ${uid()}`;
const assetName = `E2E-GEN-${uid()}`;
const doomedEmail = `leaver-${uid()}@example.com`;

test('the retired gold-mining ledger is gone; the Gold Mining business remains', async ({ page }) => {
  await login(page);
  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  await expect(nav.getByRole('link', { name: /Gold-Mining/ })).toHaveCount(0);
  // an old bookmark lands on Business Ventures instead of the removed ledger
  await page.goto('/project');
  await expect(page).toHaveURL(/\/ventures$/);
  await expect(page.getByRole('heading', { name: 'Business Ventures', level: 1 })).toBeVisible();
  await page.getByRole('cell', { name: 'Gold Mining Project' }).click();
  const d = page.getByRole('dialog', { name: 'Gold Mining Project' });
  await expect(d.getByText('Gold Mining').first()).toBeVisible();
  await expect(d.getByRole('link', { name: /ledger/i })).toHaveCount(0);
  const r = await page.request.get(`${API}/projects/gold-mining`);
  expect(r.status()).toBe(404);
});

test('add a business type, a business, assign an asset and upload a document', async ({ page, request }) => {
  // an existing equipment asset, registered through the existing asset module
  const token = await apiToken(request);
  const r = await request.post(`${API}/vehicles`, { headers: { Authorization: `Bearer ${token}` }, data: { name: assetName, category: 'EQUIPMENT' } });
  expect(r.status()).toBe(201);

  await login(page);
  await page.goto('/ventures');
  await page.getByRole('button', { name: 'Business types' }).click();
  const types = page.getByRole('dialog', { name: 'Business types' });
  await types.getByRole('button', { name: '+ Add type' }).click();
  const tf = page.getByRole('dialog', { name: 'Add business type' });
  await tf.getByLabel('Name').fill(typeName);
  await tf.getByLabel('Description').fill('Green coffee sourcing and export');
  await tf.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Business type added')).toBeVisible();
  await expect(types.getByRole('cell', { name: typeName })).toBeVisible();
  await types.getByRole('button', { name: 'Close' }).click();

  await page.getByRole('button', { name: '+ Add business' }).click();
  const vf = page.getByRole('dialog', { name: 'Add business' });
  await vf.getByLabel('Business name').fill(ventureName);
  await vf.getByLabel('Business type').selectOption({ label: typeName });
  await vf.getByLabel('Location').fill('Jimma');
  await vf.getByLabel('Responsible person').fill('Almaz');
  await vf.getByLabel('Initial capital (ETB)').fill('500000');
  await vf.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Business added')).toBeVisible();

  const detail = page.getByRole('dialog', { name: ventureName });
  await expect(detail.getByText('Jimma')).toBeVisible();
  await detail.getByRole('tab', { name: /Assets/ }).click();
  await detail.getByRole('button', { name: '+ Assign existing assets' }).click();
  const pick = page.getByRole('dialog', { name: `Assign assets to ${ventureName}` });
  await pick.getByLabel('Search').fill(assetName);
  await pick.getByLabel(`Select ${assetName}`).check();
  await pick.getByRole('button', { name: /^Assign/ }).click();
  await expect(page.getByText('1 assigned')).toBeVisible();
  await expect(detail.getByRole('cell', { name: assetName })).toBeVisible();

  await detail.getByRole('tab', { name: /Documents/ }).click();
  await detail.getByLabel('Upload a document').setInputFiles({ name: 'licence.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') });
  await detail.getByRole('button', { name: 'Upload' }).click();
  await expect(page.getByText('Document uploaded')).toBeVisible();
  await expect(detail.getByRole('cell', { name: 'licence.pdf' })).toBeVisible();

  await detail.getByRole('tab', { name: /Assets/ }).click();
  await detail.getByRole('row', { name: new RegExp(assetName) }).getByRole('button', { name: 'Remove' }).click();
  await page.getByRole('dialog', { name: `Remove ${assetName}?` }).getByRole('button', { name: 'Remove from business' }).click();
  await expect(page.getByText(/asset record is kept/)).toBeVisible();
  await detail.getByRole('tab', { name: 'Assignment history' }).click();
  await expect(detail.getByRole('cell', { name: assetName })).toBeVisible();
});

test('super admin deletes a user only after typed confirmation; history stays', async ({ page, request }) => {
  const token = await apiToken(request);
  const r = await request.post(`${API}/users`, { headers: { Authorization: `Bearer ${token}` },
    data: { full_name: 'E2E Leaver', email: doomedEmail, role: 'staff', password: 'Leaver-Strong-Pass-42' } });
  expect(r.status()).toBe(201);

  await login(page);
  await page.goto('/users');
  await page.getByLabel('Search').fill(doomedEmail);
  await page.getByRole('cell', { name: doomedEmail }).click();
  const d = page.getByRole('dialog', { name: 'E2E Leaver' });
  await d.getByRole('button', { name: 'Delete user…' }).click();
  const del = page.getByRole('dialog', { name: 'Delete user' });
  await expect(del.getByText(doomedEmail).first()).toBeVisible();
  const confirm = del.getByRole('button', { name: 'Delete user' });
  await expect(confirm).toBeDisabled();
  await del.getByLabel(`Type ${doomedEmail} to confirm`).fill('wrong@example.com');
  await del.getByLabel('Reason').fill('Left the business');
  await expect(confirm).toBeDisabled();
  await del.getByLabel(`Type ${doomedEmail} to confirm`).fill(doomedEmail);
  await confirm.click();
  await expect(page.getByText('User deleted; their history is kept')).toBeVisible();
  await expect(page.getByRole('cell', { name: doomedEmail })).toHaveCount(0);
  await page.getByLabel('Status').selectOption('deleted');
  await expect(page.getByRole('cell', { name: doomedEmail })).toBeVisible();

  const login2 = await request.post(`${API}/auth/login`, { data: { email: doomedEmail, password: 'Leaver-Strong-Pass-42' } });
  expect(login2.ok()).toBeFalsy();
});

test('audit trail shows the new events with actor, module and result', async ({ page }) => {
  await login(page);
  await page.goto('/audit');
  await page.getByLabel('Module').selectOption('users');
  await page.getByLabel('Search').fill('E2E Leaver');
  const row = page.getByRole('row', { name: /E2E Leaver/ }).filter({ hasText: 'Delete' }).first();
  await expect(row).toBeVisible();
  await row.click();
  const d = page.getByRole('dialog');
  await expect(d.getByText('Request id')).toBeVisible();
  await expect(d.getByText('Left the business')).toBeVisible();
  await d.getByRole('button', { name: 'Close' }).click();

  await page.getByLabel('Module').selectOption('business_ventures');
  await page.getByLabel('Search').fill(ventureName);
  await expect(page.getByRole('row', { name: new RegExp(ventureName) }).first()).toBeVisible();
});
