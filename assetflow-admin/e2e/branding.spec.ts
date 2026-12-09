import { expect, test, type Page } from '@playwright/test';
import { login } from './helpers';

const NAME = 'BW Family Asset Manager';

async function noBadSpelling(page: Page) {
  expect(await page.content()).not.toMatch(/familly/i);
}

async function fitsOnOneLine(page: Page, selector: string) {
  const box = await page.locator(selector).first().evaluate((el) => {
    const r = el.getBoundingClientRect();
    const lh = parseFloat(getComputedStyle(el).lineHeight) || parseFloat(getComputedStyle(el).fontSize) * 1.3;
    return { h: r.height, lh, overflow: el.scrollWidth > el.clientWidth + 1 };
  });
  expect(box.overflow, `${selector} overflows`).toBe(false);
  return box;
}

test('login page, title and sidebar use the official name (desktop)', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(`${NAME} · Admin`);
  await expect(page.locator('.login-hero .brand strong')).toHaveText(NAME);
  await expect(page.getByText(`Use your ${NAME} account.`)).toBeVisible();
  await noBadSpelling(page);
  await fitsOnOneLine(page, '.login-hero .brand strong');
  await page.screenshot({ path: 'test-results/branding-login-desktop.png' });

  await login(page);
  await expect(page.locator('.sidebar .brand strong')).toHaveText(NAME);
  await fitsOnOneLine(page, '.sidebar .brand strong');
  const logo = page.locator('.sidebar .brand img');
  await expect(logo).toHaveAttribute('src', '/logo.png');
  expect(await logo.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
  // no white plate behind the logo
  expect(await logo.evaluate((img) => getComputedStyle(img).backgroundColor)).toMatch(/rgba\(0, 0, 0, 0\)|transparent/);
  await noBadSpelling(page);
  await page.screenshot({ path: 'test-results/branding-dashboard-desktop.png' });
});

test('official name fits on a phone-sized screen', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto('/');
  await expect(page.getByText(`Use your ${NAME} account.`)).toBeVisible();
  await noBadSpelling(page);
  await page.screenshot({ path: 'test-results/branding-login-mobile.png' });
  await login(page);
  await noBadSpelling(page);
  const menu = page.getByRole('button', { name: /menu/i });
  if (await menu.count()) await menu.first().click();
  await expect(page.locator('.sidebar .brand strong')).toHaveText(NAME);
  await fitsOnOneLine(page, '.sidebar .brand strong');
  await page.waitForTimeout(500); // let the drawer finish sliding in
  await page.screenshot({ path: 'test-results/branding-sidebar-mobile.png' });
});
