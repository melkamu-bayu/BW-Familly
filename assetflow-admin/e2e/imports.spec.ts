import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

const SAMPLES = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../docs/import-samples');

async function importFile(page: Page, category: string, file: string, mode = 'skip_duplicates') {
  await page.getByTestId(`import-cat-${category}`).click();
  const wizard = page.getByTestId('import-wizard');
  await expect(wizard).toBeVisible();
  const dl = page.waitForEvent('download');
  await wizard.getByRole('button', { name: 'Download Excel template' }).click();
  expect((await dl).suggestedFilename()).toMatch(new RegExp(`${category}-import-template\\.xlsx$`));
  await page.getByTestId('import-file').setInputFiles(path.join(SAMPLES, file));
  const result = page.getByTestId('validation-result');
  await expect(result).toBeVisible();
  await expect(result.getByText('Invalid rows')).toBeVisible();
  await page.getByRole('radio', { name: new RegExp(mode === 'skip_duplicates' ? 'Skip duplicates' : mode === 'strict' ? 'Strict' : mode === 'update' ? 'Update existing' : 'Create new') }).check();
  return result;
}

test.describe.serial('Bulk Import Center', () => {
  test('imports products, purchases, sales, revenue and expenses from Excel', async ({ page, request }) => {
    await login(page);
    await page.getByRole('link', { name: 'Import Center' }).click();
    await expect(page.getByRole('heading', { name: 'Bulk Import Center' })).toBeVisible();

    const plan: [string, string, number][] = [
      ['product', 'products.xlsx', 6], ['purchase', 'purchases.xlsx', 3], ['sale', 'sales.xlsx', 4],
      ['revenue', 'revenue.xlsx', 4], ['expense', 'expenses.xlsx', 5],
    ];
    for (const [cat, file, records] of plan) {
      const result = await importFile(page, cat, file);
      await expect(result.getByTestId('no-issues').or(result.getByTestId('issues'))).toBeVisible();
      await expect(result.getByTestId('preview')).toContainText(/new/i);
      await page.screenshot({ path: `test-results/import-${cat}-preview.png`, fullPage: true });
      await result.getByRole('button', { name: 'Confirm import' }).click();
      const done = page.getByTestId('import-result');
      await expect(done).toBeVisible();
      await expect(done.getByText('Created', { exact: true })).toBeVisible();
      await expect(result).toContainText('Completed');
      await expect(done).toContainText(String(records));
      await page.screenshot({ path: `test-results/import-${cat}-result.png`, fullPage: true });
    }

    // Verify the database through the API (same data the dashboards and reports use).
    const token = await apiToken(request);
    const H = { Authorization: `Bearer ${token}` };
    const products = await (await request.get(`${API}/shop/products`, { headers: H })).json();
    const qty = (sku: string) => products.find((p: { sku: string }) => p.sku === sku).current_quantity;
    expect(qty('CEM-DAN-50')).toBe(120 + 200 - 60);
    expect(qty('REB-16MM')).toBe(40 + 40 - 10);
    expect(qty('NAIL-4IN')).toBe(150 - 12.5);
    const sales = await (await request.get(`${API}/shop/sales`, { headers: H, params: { per_page: 200 } })).json();
    expect(Number(sales.find((s: { invoice_number: string }) => s.invoice_number === 'INV-2026-0501').total_amount)).toBe(60 * 1400 + 20 * 1100 - 1000);
    const suppliers = await (await request.get(`${API}/shop/suppliers`, { headers: H })).json();
    expect(Number(suppliers.find((s: { name: string }) => s.name === 'Dangote Cement Ethiopia').outstanding_payable)).toBe(200 * 1240 + 100 * 1175);
    const revenue = await (await request.get(`${API}/revenue`, { headers: H, params: { category: 'gold_sales', per_page: 200 } })).json();
    expect(revenue.filter((r: { description: string }) => r.description?.startsWith('Gold sale to NBE')).length).toBe(2);
    const pl = await (await request.get(`${API}/reports/profit-loss`, { headers: H, params: { date_from: '2026-09-01', date_to: '2026-11-30' } })).json();
    const shop = pl.by_category.find((c: { label: string }) => /shop/i.test(c.label));
    expect(shop.revenue).toBeGreaterThanOrEqual(105000 + 3250 + 3380);   // paid sales (+ revenue rows on Shops)
    const project = pl.by_category.find((c: { label: string }) => /business ventures/i.test(c.label));   // formerly "Projects"
    expect(project.revenue).toBeGreaterThanOrEqual(385000 + 412500.5);

    // The dashboard and reports pages render with the imported data.
    await page.getByRole('link', { name: 'Reports' }).click();
    await expect(page.getByRole('heading', { name: 'Reports' })).toBeVisible();
  });

  test('re-uploading the same file creates no duplicates', async ({ page, request }) => {
    await login(page);
    await page.goto('/imports');
    const result = await importFile(page, 'sale', 'sales.xlsx');
    await expect(result).toContainText('already imported');
    await expect(page.getByTestId('mode-outcome')).toContainText('4 existing record(s) will be skipped');
    await expect(result.getByRole('button', { name: 'Confirm import' })).toBeDisabled();
    const token = await apiToken(request);
    const products = await (await request.get(`${API}/shop/products`, { headers: { Authorization: `Bearer ${token}` } })).json();
    expect(products.find((p: { sku: string }) => p.sku === 'CEM-DAN-50').current_quantity).toBe(260);
  });

  test('invalid rows are reported, downloadable, and strict mode imports nothing', async ({ page }) => {
    await login(page);
    await page.goto('/imports');
    const result = await importFile(page, 'revenue', 'revenue-with-errors.xlsx', 'strict');
    const issues = result.getByTestId('issues');
    await expect(issues).toContainText('Invalid amount');
    await expect(issues).toContainText('Date is in the future');
    await expect(issues).toContainText('not a valid revenue category');
    await expect(issues).toContainText("Business unit 'Unknown unit' not found");
    const dl = page.waitForEvent('download');
    await issues.getByRole('button', { name: 'Download error report' }).click();
    expect((await dl).suggestedFilename()).toMatch(/errors\.xlsx$/);
    await expect(page.getByTestId('mode-outcome')).toContainText('NOTHING will be imported');
    await page.screenshot({ path: 'test-results/import-errors.png', fullPage: true });
    await result.getByRole('button', { name: 'Confirm import' }).click();
    await expect(page.getByTestId('import-result')).toContainText('Strict mode: nothing imported');

    await page.getByRole('tab', { name: 'Import history' }).click();
    const hist = page.getByTestId('import-history');
    await expect(hist).toContainText('revenue-with-errors.xlsx');
    await hist.getByText('revenue-with-errors.xlsx').first().click();
    await expect(page.getByRole('dialog')).toContainText('Row-level issues');
    await page.screenshot({ path: 'test-results/import-history.png', fullPage: true });
  });

  test('works on a phone-sized screen', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await login(page);
    await page.goto('/imports');
    await page.getByTestId('import-cat-revenue').click();
    await expect(page.getByRole('button', { name: 'Download Excel template' })).toBeVisible();
    const box = await page.getByTestId('import-cat-revenue').boundingBox();
    expect(box!.width).toBeGreaterThan(300);
    await page.screenshot({ path: 'test-results/import-mobile.png', fullPage: true });
  });

  test('roles without import permission do not see the Import Center', async ({ page, request }) => {
    const token = await apiToken(request);
    const email = `import-viewer-${uid()}@example.com`;
    const password = 'Viewer-Password-2026';
    const r = await request.post(`${API}/users`, { headers: { Authorization: `Bearer ${token}` }, data: { full_name: 'Import Viewer', email, role: 'viewer', password } });
    expect(r.status()).toBe(201);
    await login(page, email, password);
    await expect(page.getByRole('link', { name: 'Import Center' })).toHaveCount(0);
    const vt = await apiToken(request, email, password);
    expect((await request.get(`${API}/imports/categories`, { headers: { Authorization: `Bearer ${vt}` } })).status()).toBe(403);
  });
});
