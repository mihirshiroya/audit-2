import { defineConfig, devices } from '@playwright/test';

const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:3000';

export default defineConfig({
  testDir: './e2e',
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    channel: process.env.E2E_BROWSER_CHANNEL,
  },
  webServer: process.env.E2E_BASE_URL ? undefined : {
    command: 'npm run dev -- --host localhost',
    url: baseURL,
    reuseExistingServer: !process.env.CI,
    env: { VITE_API_BASE_URL: process.env.VITE_API_BASE_URL ?? 'http://localhost:5000/api' },
  },
});
