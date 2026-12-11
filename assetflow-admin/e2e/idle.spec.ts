import { expect, test, type Page } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

/**
 * Automatic logout after inactivity: user-chosen limit (1-15 minutes, default
 * 15). The browser clock is fast-forwarded; the API runs on real time.
 */
test.describe.configure({ mode: 'serial' });

const email = `idle-${uid()}@example.com`;
const password = 'Idle-Strong-Pass-42';
const MESSAGE = 'You have been logged out due to inactivity. Please sign in again.';
const WARNING = 'Your session is about to expire due to inactivity.';

test.beforeAll(async ({ request }) => {
  const token = await apiToken(request);
  const r = await request.post(`${API}/users`, { headers: { Authorization: `Bearer ${token}` },
    data: { full_name: 'Idle Tester', email, role: 'viewer', password } });
  expect(r.status()).toBe(201);
});

async function setLimit(page: Page, minutes: number) {
  await page.goto('/profile');
  const setting = page.getByLabel('Log out after inactivity');
  await setting.selectOption(String(minutes));
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText(`Saved: you will be logged out after ${minutes} minute`)).toBeVisible();
  await expect(page.getByTestId('idle-current')).toContainText(`${minutes} minute`);
}

test('default is 15 minutes; warns one minute before; Continue Session keeps the session', async ({ page }) => {
  await page.clock.install();
  await login(page, email, password);
  await page.goto('/profile');
  await expect(page.getByTestId('idle-current')).toContainText('15 minutes (default)');
  await expect(page.getByLabel('Log out after inactivity').locator('option')).toHaveText(
    ['1 minute', '2 minutes', '3 minutes', '5 minutes', '10 minutes', '15 minutes (default)']);
  await page.clock.fastForward('13:00');
  await expect(page.getByRole('dialog', { name: WARNING })).toHaveCount(0);
  await page.clock.fastForward('01:05');
  const warning = page.getByRole('dialog', { name: WARNING });
  await expect(warning).toBeVisible();
  await page.screenshot({ path: 'test-results/idle/warning.png' });
  await warning.getByRole('button', { name: 'Continue Session' }).click();
  await expect(warning).toHaveCount(0);
  await page.clock.fastForward('02:00');
  await expect(page.getByRole('heading', { name: 'My Account', level: 1 })).toBeVisible();
});

test('activity resets the idle clock', async ({ page }) => {
  await page.clock.install();
  await login(page, email, password);
  for (let i = 0; i < 3; i++) {
    await page.clock.fastForward('10:00');
    await page.mouse.move(100 + i * 20, 200);
    await page.keyboard.press('Shift');
  }
  await expect(page.getByRole('dialog', { name: WARNING })).toHaveCount(0);
  await expect(page.locator('.topbar')).toBeVisible();
});

test('a chosen 2-minute limit warns after 1 minute and logs out after 2, also on the server', async ({ page, request }) => {
  await page.clock.install();
  await login(page, email, password);
  await setLimit(page, 2);
  const refresh = await page.evaluate(() => sessionStorage.getItem('assetflow.refresh'));
  await page.clock.fastForward('01:02');
  await expect(page.getByRole('dialog', { name: WARNING })).toBeVisible();
  await page.clock.fastForward('01:00');
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(MESSAGE)).toBeVisible();
  await page.screenshot({ path: 'test-results/idle/signed-out.png' });
  // ended on the server, not only in the browser
  const r = await request.post(`${API}/auth/refresh`, { data: { refresh_token: refresh } });
  expect(r.status()).toBe(401);
  const token = await apiToken(request);
  const audit = await (await request.get(`${API}/audit-logs`, { headers: { Authorization: `Bearer ${token}` },
    params: { q: 'Idle Tester', per_page: 100 } })).json();
  const actions = audit.items.map((a: { action: string }) => a.action);
  expect(actions).toContain('idle_logout');
  expect(actions).toContain('idle_setting_change');
});

test('a 1-minute limit warns 30 seconds before', async ({ page }) => {
  await page.clock.install();
  await login(page, email, password);
  await setLimit(page, 1);
  await page.clock.fastForward('00:25');
  await expect(page.getByRole('dialog', { name: WARNING })).toHaveCount(0);
  await page.clock.fastForward('00:10');
  await expect(page.getByRole('dialog', { name: WARNING })).toBeVisible();
  await page.clock.fastForward('00:30');
  await expect(page.getByText(MESSAGE)).toBeVisible({ timeout: 15_000 });
});

test('refreshing the page cannot bypass a session the server has expired', async ({ page }) => {
  test.setTimeout(150_000);
  // the limit is 1 minute (previous test); freeze the browser clock so only the server's clock runs
  await page.clock.install();
  await login(page, email, password);
  await page.clock.pauseAt(Date.now() + 1000);
  await page.waitForTimeout(65_000);   // real time: the server sees 65 s without activity
  await page.reload();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(MESSAGE)).toBeVisible();
});

test.afterAll(async ({ request }) => {
  // restore the default for any later run
  const r = await request.post(`${API}/auth/login`, { data: { email, password } });
  if (r.ok()) {
    const t = (await r.json()).access_token;
    await request.put(`${API}/auth/me/security`, { headers: { Authorization: `Bearer ${t}` }, data: { idle_timeout_minutes: 15 } });
  }
});
