import { expect, test } from '@playwright/test';

/**
 * Production smoke test: read-only. Creates no data and never uses a real
 * account (a non-existent e-mail is used, so no lockout counter moves).
 */
const ADMIN = process.env.PROD_ADMIN_URL ?? 'https://assetflow-admin.pages.dev';
const API = process.env.PROD_API_URL ?? 'https://assetflow-api.melkamubayu2.workers.dev';

test('API health, readiness and docs', async ({ request }) => {
  const health = await request.get(`${API}/health`);
  expect(health.status()).toBe(200);
  expect(await health.json()).toMatchObject({ status: 'ok', environment: 'production', version: '1.1.0' });
  const ready = await request.get(`${API}/health/ready`);
  expect(await ready.json()).toMatchObject({ status: 'ready', database: 'ok', schema_revision: '0008' });
  expect(health.headers()['x-content-type-options']).toBe('nosniff');
  expect((await request.get(`${API}/openapi.json`)).status()).toBe(200);
});

test('API enforces authentication on protected endpoints', async ({ request }) => {
  for (const path of ['/auth/me', '/dashboard/summary', '/revenue', '/users', '/audit-logs', '/backup/manifest', '/business-units', '/intelligence/overview', '/intelligence/market', '/intelligence/forecasts', '/imports/categories', '/imports/batches', '/imports/templates/revenue']) {
    const r = await request.get(`${API}/api/v1${path}`);
    expect(r.status(), path).toBe(401);
  }
  const bad = await request.post(`${API}/api/v1/auth/login`, { data: { email: 'smoke-test-nobody@example.com', password: 'x' } });
  // 401 (not 500) also proves the JWT secret binding and DB are working.
  expect(bad.status()).toBe(401);
  const body = await bad.json();
  expect(body.success).toBe(false);
});

test('a 3 MB import upload reaches the API through the admin domain (no proxy size limit below the app limit)', async ({ request }) => {
  // Unauthenticated, so nothing is stored: the app must answer 401, not a proxy 413.
  const r = await request.post(`${ADMIN}/api/v1/imports/revenue/validate`, {
    multipart: { file: { name: 'smoke.csv', mimeType: 'text/csv', buffer: Buffer.alloc(3 * 1024 * 1024, 'a') } },
  });
  expect(r.status()).toBe(401);
});

test('CORS allows the admin origin', async ({ request }) => {
  const r = await request.fetch(`${API}/api/v1/auth/login`, {
    method: 'OPTIONS',
    headers: { Origin: ADMIN, 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type' },
  });
  expect(r.status()).toBe(200);
  expect(r.headers()['access-control-allow-origin']).toBeTruthy();
});

test('admin domain proxies the API same-origin', async ({ request }) => {
  const r = await request.post(`${ADMIN}/api/v1/auth/login`, { data: { email: 'smoke-test-nobody@example.com', password: 'x' } });
  expect(r.status()).toBe(401);
  expect((await r.json()).error).toBe('Invalid credentials');
});

test('admin site loads with security headers and reaches the API', async ({ page, request }) => {
  const res = await request.get(ADMIN);
  expect(res.status()).toBe(200);
  expect(res.headers()['content-security-policy']).toContain("frame-ancestors 'none'");
  // SPA deep links resolve to the app.
  expect((await request.get(`${ADMIN}/vehicles`)).status()).toBe(200);
  expect((await request.get(`${ADMIN}/intelligence`)).status()).toBe(200);
  expect((await request.get(`${ADMIN}/imports`)).status()).toBe(200);

  const errors: string[] = [];
  page.on('console', (m) => m.type() === 'error' && !m.text().includes('401') && errors.push(m.text()));
  await page.goto(ADMIN);
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await page.getByLabel('Email').fill('smoke-test-nobody@example.com');
  await page.getByLabel('Password').fill('not-a-real-password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  // A 401 message (not "cannot reach the server") proves browser -> CORS -> API -> DB works.
  await expect(page.getByRole('alert')).toContainText('Incorrect email or password', { timeout: 15_000 });
  // Hosting networks may inject analytics beacons; the CSP blocking those is intended.
  expect(errors.filter((e) => /Content Security Policy|CORS/i.test(e) && !/cloudflareinsights/.test(e))).toEqual([]);
});
