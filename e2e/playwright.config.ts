import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests drive the real stack: `start-stack.sh` migrates a fresh
 * database in a temporary directory and runs the API and the web app on ports
 * kept for these tests, so a run never meets another run's data or a
 * developer's own servers.
 */
const WEB = 'http://127.0.0.1:5185';

export default defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  // The specs share one database and tell one story each; they are not run side by side.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }]],
  use: {
    baseURL: WEB,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', testIgnore: /access(ibility|-keys)\.spec\.ts/, use: { ...devices['Desktop Chrome'] } },
    // After the others: the first spec of a run sets the server up, and the accounts spec is that spec.
    // Alphabetically these two would come before it.
    { name: 'access-keys', testMatch: /access-keys\.spec\.ts/, dependencies: ['chromium'], use: { ...devices['Desktop Chrome'] } },
    { name: 'accessibility', testMatch: /accessibility\.spec\.ts/, dependencies: ['chromium'], use: { ...devices['Desktop Chrome'] } },
  ],
  webServer: {
    command: './start-stack.sh',
    // Through the web app's proxy, so both halves are known to be up.
    url: `${WEB}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    // The script removes its temporary directory when it is asked to stop.
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
    // The API logs every request; that is worth reading in CI and noise at a desk.
    stdout: 'ignore',
    stderr: process.env.CI ? 'pipe' : 'ignore',
  },
});
