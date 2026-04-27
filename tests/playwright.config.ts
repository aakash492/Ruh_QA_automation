import { defineConfig, devices } from '@playwright/test';
import path from 'path';

const AUTH_FILE = path.join(__dirname, '.auth', 'user.json');

export default defineConfig({
  testDir: './scripts',
  timeout: 30000,
  retries: 1,
  workers: 4,
  reporter: [
    ['html', { outputFolder: '../data/playwright-report', open: 'never' }],
    ['json', { outputFile: '../data/playwright-results.json' }],
    ['list'],
  ],
  use: {
    baseURL: 'https://app-qa.ruh.ai',
    screenshot: 'on',
    video: 'on',
    trace: 'on-first-retry',
  },
  projects: [
    // Setup: login once and save auth state
    { name: 'setup', testMatch: /auth\.setup\.ts/, use: { ...devices['Desktop Chrome'] } },

    // Auth-free tests (login, signup, forgot-password)
    { name: 'chromium-noauth', testMatch: /login|signup|forgot-password/, use: { ...devices['Desktop Chrome'] } },
    { name: 'firefox-noauth', testMatch: /login|signup|forgot-password/, use: { ...devices['Desktop Firefox'] } },
    { name: 'webkit-noauth', testMatch: /login|signup|forgot-password/, use: { ...devices['Desktop Safari'] } },

    // Auth-required tests (reuse saved login state)
    {
      name: 'chromium',
      testIgnore: /login|signup|forgot-password|auth\.setup/,
      dependencies: ['setup'],
      use: { ...devices['Desktop Chrome'], storageState: AUTH_FILE },
    },
    {
      name: 'firefox',
      testIgnore: /login|signup|forgot-password|auth\.setup/,
      dependencies: ['setup'],
      use: { ...devices['Desktop Firefox'], storageState: AUTH_FILE },
    },
    {
      name: 'webkit',
      testIgnore: /login|signup|forgot-password|auth\.setup/,
      dependencies: ['setup'],
      use: { ...devices['Desktop Safari'], storageState: AUTH_FILE },
    },
  ],
});
