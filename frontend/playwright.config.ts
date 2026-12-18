import { defineConfig, devices } from '@playwright/test'

// Journeys run against the real stack started by `make e2e` (infra/scripts/e2e.sh):
// the api on 8100 and this dev server on 5174, apart from the dev stack's ports.
const apiTarget = process.env.E2E_API_URL ?? 'http://localhost:8100'
// Only for machines with a preinstalled Chromium of another version; normally unset.
const executablePath = process.env.E2E_CHROMIUM_PATH

export default defineConfig({
  testDir: 'e2e',
  // The journeys share one database and run in order.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: 'http://localhost:5174',
    // AGENTS §13: traces off by default; rerun one failing test with --trace on.
    trace: 'off',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        ...(executablePath ? { launchOptions: { executablePath } } : {}),
      },
    },
  ],
  webServer: {
    command: 'pnpm exec vite --port 5174',
    url: 'http://localhost:5174',
    env: { API_PROXY_TARGET: apiTarget },
    reuseExistingServer: false,
  },
})
