import { defineConfig } from '@playwright/test';

/**
 * E2E against a running API + built admin site.
 *   E2E_BASE_URL  (default http://127.0.0.1:4173)   admin site
 *   E2E_API_URL   (default http://127.0.0.1:8000/api/v1)
 *   E2E_ADMIN_EMAIL / E2E_ADMIN_PASSWORD           super_admin credentials
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  workers: 1,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:4173',
    channel: process.env.PW_CHANNEL ?? undefined,
    launchOptions: process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : undefined,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  // Serves the already-built dist/ (reuses one that is already running).
  webServer: {
    command: 'npx vite preview --host 127.0.0.1 --port 4173 --strictPort',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: true,
    timeout: 60_000,
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } }, testIgnore: /responsive/ },
    { name: 'tablet', use: { viewport: { width: 820, height: 1180 } }, testMatch: /responsive/ },
  ],
});
