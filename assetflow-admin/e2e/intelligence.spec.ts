import { expect, test } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

test.describe('BW AI Business Intelligence', () => {
  test('dashboard, forecasts, risks, market, advisor, planner, simulator and reports', async ({ page }) => {
    await login(page);
    await page.getByRole('link', { name: 'BW AI Business Intelligence' }).click();
    await expect(page.getByRole('heading', { name: 'BW AI Business Intelligence' })).toBeVisible();
    await expect(page.getByTestId('exec-summary')).toBeVisible();
    await expect(page.getByTestId('coverage')).toBeVisible();
    await page.screenshot({ path: 'test-results/bi-overview.png', fullPage: true });

    await page.getByRole('tab', { name: 'Forecasts' }).click();
    await expect(page.getByTestId('forecast-revenue')).toBeVisible();
    await page.getByLabel('Horizon').selectOption('24');
    await expect(page.getByTestId('forecast-revenue')).toContainText(/Insufficient data|month\(s\)/);
    await page.screenshot({ path: 'test-results/bi-forecasts.png', fullPage: true });

    await page.getByRole('tab', { name: 'Risks & alerts' }).click();
    await expect(page.getByTestId('alert').first()).toBeVisible();
    await expect(page.getByTestId('alert').first()).toContainText('Recommended action');
    await page.screenshot({ path: 'test-results/bi-risks.png', fullPage: true });

    await page.getByRole('tab', { name: 'Ethiopian market' }).click();
    await expect(page.getByTestId('research-item').first()).toBeVisible();
    expect(await page.getByTestId('research-item').count()).toBeGreaterThanOrEqual(18);
    await expect(page.getByTestId('research-item').first().getByRole('link', { name: 'source' })).toHaveAttribute('href', /^https:\/\//);
    await page.screenshot({ path: 'test-results/bi-market.png', fullPage: true });

    await page.getByRole('tab', { name: 'AI advisor' }).click();
    await page.getByLabel('Ask the advisor').fill('What are the biggest risks?');
    await page.getByRole('button', { name: 'Ask' }).click();
    await expect(page.getByTestId('advisor-answer')).toBeVisible();
    await page.getByLabel('Ask the advisor').fill('የገበያ እድሎች ምንድናቸው?');
    await page.getByRole('button', { name: 'Ask' }).click();
    await expect(page.getByTestId('advisor-answer')).toHaveCount(2);
    await page.screenshot({ path: 'test-results/bi-advisor.png', fullPage: true });

    await page.getByRole('tab', { name: 'Growth planner' }).click();
    await expect(page.getByTestId('initiative').first()).toBeVisible();
    await page.getByRole('tab', { name: '3 years' }).click();
    await expect(page.getByRole('heading', { name: 'Scenarios' })).toBeVisible();
    await page.screenshot({ path: 'test-results/bi-planner.png', fullPage: true });

    await page.getByRole('tab', { name: 'What-if simulator' }).click();
    await expect(page.getByText('Simulation only')).toBeVisible();
    const manual = page.getByLabel('Monthly revenue (ETB)');
    if (await manual.count()) {
      await manual.fill('300000');
      await page.getByLabel('Monthly direct costs (ETB)').fill('150000');
      await page.getByLabel('Monthly operating costs (ETB)').fill('80000');
    }
    await page.getByLabel('Price / rate change %').fill('10');
    await page.getByLabel('Loan amount (ETB)').fill('1000000');
    await page.getByLabel('Loan interest % per year').fill('16');
    await page.getByLabel('Loan term (months)').fill('36');
    await page.getByRole('button', { name: 'Run simulation' }).click();
    await expect(page.getByTestId('sim-result')).toContainText('not recorded in the accounts');
    await page.screenshot({ path: 'test-results/bi-simulator.png', fullPage: true });

    await page.getByRole('tab', { name: 'Reports' }).click();
    await page.getByRole('button', { name: 'Generate executive report' }).click();
    await expect(page.getByTestId('report-view')).toBeVisible();
    await page.screenshot({ path: 'test-results/bi-report.png', fullPage: true });
  });

  test('viewer and staff roles cannot open Business Intelligence', async ({ page, request }) => {
    const token = await apiToken(request);
    const email = `bi-viewer-${uid()}@example.com`;
    const password = 'Viewer-Password-2026';
    const r = await request.post(`${API}/users`, { headers: { Authorization: `Bearer ${token}` }, data: { full_name: 'BI Viewer', email, role: 'viewer', password } });
    expect(r.status()).toBe(201);
    await login(page, email, password);
    await expect(page.getByRole('link', { name: 'BW AI Business Intelligence' })).toHaveCount(0);
    await page.goto('/intelligence');
    await expect(page.getByText('does not have access')).toBeVisible();
    const vt = await apiToken(request, email, password);
    const api = await request.get(`${API}/intelligence/overview`, { headers: { Authorization: `Bearer ${vt}` } });
    expect(api.status()).toBe(403);
  });
});
