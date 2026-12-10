import { defineConfig, devices } from '@playwright/test';

/**
 * Records the narrated product walkthrough (docs/demo/audit-copilot-demo.mp4).
 * Run with the backend on :5000 after `seed_demo`: `DEMO_PASSWORD=… npm run demo:record`.
 * Kept out of the normal e2e suite because it is slow on purpose (paced for viewers).
 */
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:3000';

export default defineConfig({
  testDir: './demo',
  outputDir: './demo-output',
  timeout: 600_000,
  workers: 1,
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    viewport: { width: 1440, height: 900 },
    video: { mode: 'on', size: { width: 1440, height: 900 } },
    launchOptions: { slowMo: 120 },
    channel: process.env.E2E_BROWSER_CHANNEL,
  },
  webServer: process.env.E2E_BASE_URL ? undefined : {
    command: 'npm run dev -- --host localhost',
    url: baseURL,
    reuseExistingServer: true,
    env: { VITE_API_BASE_URL: process.env.VITE_API_BASE_URL ?? 'http://localhost:5000/api' },
  },
});
