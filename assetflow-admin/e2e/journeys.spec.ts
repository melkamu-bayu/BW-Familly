import { expect, test } from '@playwright/test';
import { ADMIN, API, apiToken, login, uid } from './helpers';

test.describe.configure({ mode: 'serial' });

const vehicleName = `E2E-TRK-${uid()}`;
const productName = `E2E Cement ${uid()}`;
const houseName = `E2E-House-${uid()}`;
const viewerEmail = `viewer-${uid()}@example.com`;
const viewerPassword = 'Viewer-Strong-Pass-42';

test('rejects bad credentials, then signs in and loads the dashboard', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Email').fill(ADMIN.email);
  await page.getByLabel('Password').fill('wrong-password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('alert')).toContainText('Incorrect email or password');
  await login(page);
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  await expect(page.getByText('Cash & bank balance')).toBeVisible();
});

test('register, view, edit a vehicle and log maintenance', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Vehicles, Machines & Equipment' }).click();
  await page.getByRole('button', { name: '+ Register asset' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Name / asset number').fill(vehicleName);
  await dialog.getByLabel('Plate number').fill(`AA-${uid()}`);
  await dialog.getByLabel('Mileage (km)').fill('1000');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Asset registered')).toBeVisible();

  // Duplicate registration is refused by the API and shown to the user.
  await page.getByRole('button', { name: '+ Register asset' }).click();
  await page.getByRole('dialog').getByLabel('Name / asset number').fill(vehicleName);
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('already exists');
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();

  await page.getByLabel('Search').fill(vehicleName);
  await page.getByRole('cell', { name: vehicleName }).click();
  await expect(page.getByRole('dialog', { name: vehicleName })).toBeVisible();
  await page.getByLabel('Work done').fill('Oil and filter change');
  await page.getByLabel('Cost (ETB)').fill('1200');
  await page.getByRole('button', { name: 'Add maintenance' }).click();
  await expect(page.getByRole('cell', { name: 'Oil and filter change' })).toBeVisible();
  await page.getByRole('button', { name: 'Edit details' }).click();
  await page.getByRole('dialog').getByLabel('Status').selectOption('maintenance');
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Asset updated')).toBeVisible();
  await expect(page.getByRole('row', { name: new RegExp(vehicleName) }).getByText('Maintenance')).toBeVisible();
});

test('record revenue and expense; balances, filters and deletion', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Accounts' }).click();
  const cashRow = page.getByRole('row', { name: /Main Bank Account/ });
  const before = await cashRow.locator('td').last().innerText();

  await page.getByRole('link', { name: 'Revenue & Expenses' }).click();
  await page.getByRole('button', { name: '+ New revenue' }).click();
  let d = page.getByRole('dialog');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(d.getByText('Choose a business unit')).toBeVisible();
  await d.getByLabel('Business unit').selectOption({ label: `${vehicleName} · Vehicles` });
  await d.getByLabel('Deposit to account').selectOption({ index: 1 });
  await d.getByLabel('Category').selectOption('trip_income');
  await d.getByLabel('Amount (ETB)').fill('5000.50');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Revenue recorded')).toBeVisible();

  await page.getByLabel('Business unit').selectOption({ label: `${vehicleName} · Vehicles` });
  await expect(page.getByRole('cell', { name: 'ETB 5,000.50' })).toBeVisible();

  await page.getByRole('tab', { name: 'Expenses' }).click();
  await page.getByRole('button', { name: '+ New expense' }).click();
  d = page.getByRole('dialog');
  await d.getByLabel('Business unit').selectOption({ label: `${vehicleName} · Vehicles` });
  await d.getByLabel('Paid from account').selectOption({ index: 1 });
  await d.getByLabel('Category').selectOption('fuel');
  await d.getByLabel('Amount (ETB)').fill('800');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Expense recorded')).toBeVisible();
  await page.getByRole('row', { name: /ETB 800\.00/ }).getByRole('button', { name: 'Delete' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
  await expect(page.getByText('Expense deleted')).toBeVisible();

  await page.getByRole('link', { name: 'Vehicles, Machines & Equipment' }).click();
  await page.getByLabel('Search').fill(vehicleName);
  await page.getByRole('cell', { name: vehicleName }).click();
  const dialog = page.getByRole('dialog', { name: vehicleName });
  await expect(dialog.getByText('ETB 5,000.50').first()).toBeVisible(); // revenue = profit (expense deleted)

  await page.goto('/accounts');
  const after = await page.getByRole('row', { name: /Main Bank Account/ }).locator('td').last().innerText();
  expect(after).not.toEqual(before);
});

test('mobile-app offline sync appears in the admin console', async ({ page, request }) => {
  const token = await apiToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const units = await (await request.get(`${API}/business-units?unit_type=vehicle`, { headers })).json();
  const unit = units.find((u: { name: string }) => u.name === vehicleName);
  const accounts = await (await request.get(`${API}/accounts`, { headers })).json();
  const key = crypto.randomUUID();
  const push = await request.post(`${API}/sync/push`, {
    headers,
    data: { items: [{ entity_type: 'revenue', client_created_at: new Date().toISOString(), payload: {
      idempotency_key: key, business_unit_id: unit.id, account_id: accounts[0].id, category: 'trip_income',
      amount: '777.77', txn_date: new Date().toISOString().slice(0, 10), description: 'Recorded offline on phone' } }] },
  });
  expect((await push.json()).results[0].status).toBe('applied');
  // A retried push (dropped response on the phone) must not double-post.
  const retry = await request.post(`${API}/sync/push`, { headers, data: { items: [{ entity_type: 'revenue', client_created_at: new Date().toISOString(), payload: {
    idempotency_key: key, business_unit_id: unit.id, account_id: accounts[0].id, category: 'trip_income', amount: '777.77', txn_date: new Date().toISOString().slice(0, 10) } }] } });
  expect((await retry.json()).results[0].status).toBe('duplicate');

  await login(page);
  await page.getByRole('link', { name: 'Revenue & Expenses' }).click();
  await page.getByLabel('Business unit').selectOption({ label: `${vehicleName} · Vehicles` });
  await expect(page.getByRole('cell', { name: 'ETB 777.77' })).toHaveCount(1);
  await expect(page.getByText('Recorded offline on phone')).toBeVisible();
});

test('shop: product, purchase, sale and oversell protection', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Shop & Inventory' }).click();
  await page.getByRole('button', { name: '+ Product' }).click();
  let d = page.getByRole('dialog');
  await d.getByLabel('Name').fill(productName);
  await d.getByLabel('Unit').selectOption('bag');
  await d.getByLabel('Cost price').fill('500');
  await d.getByLabel('Selling price').fill('650');
  await d.getByLabel('Minimum stock level').fill('5');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Product added')).toBeVisible();

  await page.getByRole('button', { name: 'Record purchase' }).click();
  d = page.getByRole('dialog');
  await d.getByLabel('Invoice number').fill(`PI-${uid()}`);
  await d.getByLabel('Payment').selectOption('paid');
  await d.getByLabel('Paid from').selectOption({ index: 1 });
  await d.getByLabel('Product 1').selectOption({ label: `${productName} (0 bag)` });
  await d.getByLabel('Quantity').fill('20');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Purchase recorded')).toBeVisible();
  await expect(page.getByRole('row', { name: new RegExp(productName) })).toContainText('20 bag');

  await page.getByRole('button', { name: 'Record sale' }).click();
  d = page.getByRole('dialog');
  await d.getByLabel('Invoice number').fill(`SI-${uid()}`);
  await d.getByLabel('Received into').selectOption({ index: 1 });
  await d.getByLabel('Product 1').selectOption({ label: `${productName} (20 bag)` });
  await d.getByLabel('Quantity').fill('25');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(d.getByRole('alert')).toContainText('Only 20 bag');
  await d.getByLabel('Quantity').fill('8');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Sale recorded')).toBeVisible();
  await expect(page.getByRole('row', { name: new RegExp(productName) })).toContainText('12 bag');
});

test('rental house: add, tenant, partial rent, outstanding balance', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Rental Houses' }).click();
  await page.getByRole('button', { name: '+ Add property' }).click();
  let d = page.getByRole('dialog');
  await d.getByLabel('Name').fill(houseName);
  await d.getByLabel('Monthly rent (ETB)').fill('9000');
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Property added')).toBeVisible();
  await page.getByRole('cell', { name: houseName }).click();
  d = page.getByRole('dialog', { name: houseName });
  await d.getByLabel('Amount paid now').fill('4000');
  await d.getByLabel('Received into').selectOption({ index: 1 });
  await d.getByRole('button', { name: 'Record payment' }).click();
  await expect(d.getByRole('cell', { name: 'Partial' })).toBeVisible();
  await expect(d.getByText('ETB 5,000.00').first()).toBeVisible();
});

test('reports load and export a file', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Reports' }).click();
  await expect(page.getByText('Revenue').first()).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'P&L CSV' }).click()]);
  expect(file.suggestedFilename()).toMatch(/profit-loss.*\.csv/);
  await page.getByRole('tab', { name: 'By asset' }).click();
  await expect(page.getByRole('cell', { name: vehicleName })).toBeVisible();
});

test('role restrictions: a viewer can read but not write or administer', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Users & Roles' }).click();
  await page.getByRole('button', { name: '+ Add user' }).click();
  const d = page.getByRole('dialog');
  await d.getByLabel('Full name').fill('E2E Viewer');
  await d.getByLabel('Email').fill(viewerEmail);
  await d.getByLabel('Role').selectOption('viewer');
  await d.getByLabel('Initial password').fill(viewerPassword);
  await d.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('User created')).toBeVisible();
  await page.getByRole('button', { name: 'Sign out' }).click();

  await login(page, viewerEmail, viewerPassword);
  await expect(page.getByRole('link', { name: 'Users & Roles' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Audit Trail' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Revenue & Expenses' }).click();
  await expect(page.getByRole('button', { name: '+ New revenue' })).toHaveCount(0);
  await page.goto('/users');
  await expect(page.getByText('does not have access')).toBeVisible();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
});

test('audit trail records the session', async ({ page }) => {
  await login(page);
  await page.getByRole('link', { name: 'Audit Trail' }).click();
  await page.getByLabel('Entity').selectOption('user');
  await expect(page.getByRole('cell', { name: 'User' }).first()).toBeVisible();
});
