import { defineConfig, devices } from '@playwright/test';

// End-to-end tests against the real app on its own ports (API 8100, web 5180) and its own throwaway database
// (.e2e/e2e.db, re-seeded every run), so test accounts and posts never appear in the demo data.
// Run from the repo root: npm run e2e
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:5180', locale: 'en-IN', trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'phone', use: { ...devices['Pixel 7'] } },
  ],
  webServer: [
    {
      command: 'node e2e/start-api.mjs',
      url: 'http://127.0.0.1:8100/api/v1/health',
      reuseExistingServer: false,
      timeout: 600_000,
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 5180 --strictPort',
      url: 'http://127.0.0.1:5180',
      reuseExistingServer: false,
      env: { API_PORT: '8100' },
    },
  ],
});
