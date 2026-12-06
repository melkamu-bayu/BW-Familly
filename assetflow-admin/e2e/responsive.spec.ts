import { expect, test } from '@playwright/test';
import { login } from './helpers';

test('tablet layout: collapsible menu and no horizontal page overflow', async ({ page }) => {
  await login(page);
  await expect(page.getByRole('button', { name: 'Open menu' })).toBeVisible();
  for (const path of ['/', '/transactions', '/vehicles', '/shop', '/reports']) {
    await page.goto(path);
    await page.waitForLoadState('networkidle');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `horizontal overflow on ${path}`).toBeLessThanOrEqual(1);
  }
  await page.getByRole('button', { name: 'Open menu' }).click();
  await page.getByRole('link', { name: 'Accounts' }).click();
  await expect(page.getByRole('heading', { name: 'Accounts', level: 1 })).toBeVisible();
});
