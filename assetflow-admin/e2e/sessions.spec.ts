import { expect, test, type Browser, type Page } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

test.describe.configure({ mode: 'serial' });

const email = `sessions-${uid()}@example.com`;
const password = 'Sessions-Strong-Pass-42';

async function signIn(browser: Browser, viewport = { width: 1366, height: 768 }, userAgent?: string) {
  const ctx = await browser.newContext({ viewport, userAgent });
  const page = await ctx.newPage();
  await login(page, email, password);
  return { ctx, page };
}

const refreshTokenOf = (page: Page) => page.evaluate(() => sessionStorage.getItem('assetflow.refresh'));

test.beforeAll(async ({ request }) => {
  const token = await apiToken(request);
  const r = await request.post(`${API}/users`, { headers: { Authorization: `Bearer ${token}` },
    data: { full_name: 'Sessions Tester', email, role: 'accountant', password } });
  expect(r.status()).toBe(201);
});

test('lists sessions with this device marked; signs out one other session, which loses access at once', async ({ browser }) => {
  const laptop = await signIn(browser, { width: 1366, height: 768 },
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36');
  const phone = await signIn(browser, { width: 390, height: 844 },
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1');

  await laptop.page.goto('/profile');
  const section = laptop.page.getByRole('region', { name: 'Security & Active Sessions' });
  await expect(section).toBeVisible();
  const current = section.getByTestId('current-session');
  await expect(current).toContainText('This device');
  await expect(current).toContainText('Chrome on Windows');
  const other = section.getByTestId('session').filter({ hasText: 'Safari on iOS 18' });
  await expect(other).toHaveCount(1);
  await expect(current.getByRole('button', { name: /Sign out/ })).toHaveCount(0);

  await other.getByRole('button', { name: /Sign out/ }).click();
  const confirm = laptop.page.getByRole('dialog', { name: 'Sign out this session?' });
  await expect(confirm).toContainText('Safari on iOS 18');
  await confirm.getByRole('button', { name: 'Sign out session' }).click();
  await expect(laptop.page.getByText('Session signed out')).toBeVisible();
  await expect(section.getByTestId('session').filter({ hasText: 'Safari on iOS 18' })).toHaveCount(0);

  // the phone is signed out on its next request
  await phone.page.goto('/profile');
  await expect(phone.page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });
  await laptop.page.screenshot({ path: 'test-results/sessions/desktop-sessions.png', fullPage: true });
  await laptop.ctx.close();
  await phone.ctx.close();
});

test('Log Out All Other Devices keeps this device (phone layout)', async ({ browser }) => {
  const a = await signIn(browser);
  const b = await signIn(browser);
  const phone = await signIn(browser, { width: 360, height: 800 });
  await phone.page.goto('/profile');
  const section = phone.page.getByRole('region', { name: 'Security & Active Sessions' });
  await expect(section.getByTestId('session')).not.toHaveCount(0);
  // fits the phone screen
  const overflow = await phone.page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await section.getByRole('button', { name: 'Log Out All Other Devices' }).click();
  const dialog = phone.page.getByRole('dialog', { name: 'Log out all other devices?' });
  const confirm = dialog.getByRole('button', { name: 'Log Out All Other Devices' });
  await confirm.click();
  await expect(phone.page.getByText(/other session\(s\) signed out/)).toBeVisible();
  await expect(section.getByTestId('session')).toHaveCount(0);
  await expect(section.getByTestId('current-session')).toBeVisible();
  await phone.page.screenshot({ path: 'test-results/sessions/phone-sessions.png', fullPage: true });
  for (const other of [a, b]) {
    await other.page.goto('/accounts');
    await expect(other.page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });
  }
  await phone.page.goto('/accounts');
  await expect(phone.page.getByRole('heading', { name: 'Accounts', level: 1 })).toBeVisible();
  for (const s of [a, b, phone]) await s.ctx.close();
});

test('Log Out Everywhere ends every session including this one and returns to sign-in', async ({ browser, request }) => {
  const other = await signIn(browser);
  const me = await signIn(browser, { width: 412, height: 915 });
  await me.page.goto('/profile');
  const section = me.page.getByRole('region', { name: 'Security & Active Sessions' });
  await expect(section.getByTestId('current-session')).toBeVisible();
  const myRefresh = await refreshTokenOf(me.page);   // the token in use right now
  await section.getByRole('button', { name: 'Log Out Everywhere' }).click();
  await me.page.getByRole('dialog', { name: 'Log out everywhere?' }).getByRole('button', { name: 'Log Out Everywhere' }).click();
  await expect(me.page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });
  // server-side: the old refresh token no longer works
  const r = await request.post(`${API}/auth/refresh`, { data: { refresh_token: myRefresh } });
  expect(r.status()).toBe(401);
  await other.page.goto('/accounts');
  await expect(other.page.getByRole('button', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });
  await other.ctx.close();
  await me.ctx.close();
});

test('normal sign-out ends the session on the server', async ({ browser, request }) => {
  const s = await signIn(browser);
  const refresh = await refreshTokenOf(s.page);
  expect(refresh).toBeTruthy();
  await s.page.getByRole('button', { name: 'Sign out' }).click();
  await expect(s.page.getByRole('button', { name: 'Sign in' })).toBeVisible();
  const r = await request.post(`${API}/auth/refresh`, { data: { refresh_token: refresh } });
  expect(r.status()).toBe(401);
  await s.ctx.close();
});

test('session actions are in the audit trail', async ({ page }) => {
  await login(page);
  await page.goto('/audit');
  await page.getByLabel('Search').fill('Sessions Tester');
  await expect(page.getByRole('row', { name: /Sessions Tester/ }).filter({ hasText: /Session Revoke/ }).first()).toBeVisible();
  await expect(page.getByRole('row', { name: /Sessions Tester/ }).filter({ hasText: /Logout Others/ }).first()).toBeVisible();
  await expect(page.getByRole('row', { name: /Sessions Tester/ }).filter({ hasText: /Logout Everywhere/ }).first()).toBeVisible();
});
