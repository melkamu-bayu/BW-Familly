import { expect, test } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

/**
 * Automatic sign-out after 15 minutes without activity (the server's
 * SESSION_IDLE_TIMEOUT_MINUTES). The browser clock is fast-forwarded; the
 * API runs on real time.
 */
const email = `idle-${uid()}@example.com`;
const password = 'Idle-Strong-Pass-42';

test.beforeAll(async ({ request }) => {
  const token = await apiToken(request);
  const r = await request.post(`${API}/users`, { headers: { Authorization: `Bearer ${token}` },
    data: { full_name: 'Idle Tester', email, role: 'viewer', password } });
  expect(r.status()).toBe(201);
});

test('warns one minute before, "Stay signed in" keeps the session', async ({ page }) => {
  await page.clock.install();
  await login(page, email, password);
  await page.goto('/vehicles');
  await expect(page.getByRole('heading', { name: 'Vehicles, Machines & Equipment', level: 1 })).toBeVisible();
  await page.clock.fastForward('13:00');
  await expect(page.getByRole('dialog', { name: 'Are you still there?' })).toHaveCount(0);
  await page.clock.fastForward('01:05');
  const warning = page.getByRole('dialog', { name: 'Are you still there?' });
  await expect(warning).toBeVisible();
  await expect(warning.getByRole('timer')).toContainText('signed out in');
  await page.screenshot({ path: 'test-results/idle/warning.png' });
  await warning.getByRole('button', { name: 'Stay signed in' }).click();
  await expect(warning).toHaveCount(0);
  await page.clock.fastForward('02:00');
  await expect(page.getByRole('heading', { name: 'Vehicles, Machines & Equipment', level: 1 })).toBeVisible();
});

test('activity resets the idle clock', async ({ page }) => {
  await page.clock.install();
  await login(page, email, password);
  for (let i = 0; i < 3; i++) {
    await page.clock.fastForward('10:00');
    await page.mouse.move(100 + i * 20, 200);
    await page.keyboard.press('Shift');
  }
  // 30 minutes passed in total, never 14 in a row
  await expect(page.getByRole('dialog', { name: 'Are you still there?' })).toHaveCount(0);
  await expect(page.locator('.topbar')).toBeVisible();
});

test('signs out after 15 minutes without activity, also on the server', async ({ page, request, browserName }) => {
  test.skip(browserName !== 'chromium');
  await page.clock.install();
  await login(page, email, password);
  const refresh = await page.evaluate(() => sessionStorage.getItem('assetflow.refresh'));
  await page.clock.fastForward('14:10');
  await expect(page.getByRole('dialog', { name: 'Are you still there?' })).toBeVisible();
  await page.clock.fastForward('01:00');
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('You were signed out after 15 minutes of inactivity.')).toBeVisible();
  await page.screenshot({ path: 'test-results/idle/signed-out.png' });
  // the session is ended on the server, not just in the browser
  const r = await request.post(`${API}/auth/refresh`, { data: { refresh_token: refresh } });
  expect(r.status()).toBe(401);
  const token = await apiToken(request);
  const audit = await (await request.get(`${API}/audit-logs`, { headers: { Authorization: `Bearer ${token}` },
    params: { q: 'Idle Tester', action: 'idle_logout' } })).json();
  expect(audit.items.length).toBeGreaterThan(0);
});
