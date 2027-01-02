import { defineConfig, devices } from '@playwright/test'

// Browser tests run against a running stack with demo mode on:
//   docker compose up -d --build   (with DEMO_MODE=true in .env)
//   npm run e2e
// E2E_BASE_URL points them somewhere else. E2E_CHANNEL=chrome uses the Chrome that is
// already installed instead of the browser Playwright downloads.
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:8080',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], channel: process.env.E2E_CHANNEL || undefined },
    },
  ],
})
