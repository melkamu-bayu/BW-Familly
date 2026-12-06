import { expect, type APIRequestContext, type Page } from '@playwright/test';

export const API = process.env.E2E_API_URL ?? 'http://127.0.0.1:8000/api/v1';
export const ADMIN = { email: process.env.E2E_ADMIN_EMAIL ?? 'admin@assetflow.app', password: process.env.E2E_ADMIN_PASSWORD ?? 'ChangeMe123!' };
export const uid = () => Math.random().toString(36).slice(2, 8);

export async function login(page: Page, email = ADMIN.email, password = ADMIN.password) {
  await page.goto('/');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeAttached();
  await expect(page.locator('.topbar')).toBeVisible();
}

export async function apiToken(request: APIRequestContext, email = ADMIN.email, password = ADMIN.password) {
  const r = await request.post(`${API}/auth/login`, { data: { email, password } });
  expect(r.ok()).toBeTruthy();
  return (await r.json()).access_token as string;
}
