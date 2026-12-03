import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';

const results = process.env.E2E_RESULTS_DIR;
const baseURL = process.env.FRONTEND_URL;
if (!results || !baseURL || !process.env.E2E_RUN_ID) {
  throw new Error('Run browser E2E through make verify-e2e to prepare isolated services');
}

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  outputDir: path.join(results, 'browser-artifacts'),
  reporter: [
    ['list'],
    ['html', { outputFolder: path.join(results, 'html-report'), open: 'never' }],
    ['junit', { outputFile: path.join(results, 'browser.xml') }],
  ],
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    serviceWorkers: 'block',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', grepInvert: /@mobile/, use: { browserName: 'chromium' } },
    { name: 'mobile-chromium', grep: /@mobile/, use: { ...devices['Pixel 7'], viewport: { width: 360, height: 800 } } },
    { name: 'mobile-webkit', grep: /@mobile/, use: { ...devices['iPhone 14 Pro Max'] } },
  ],
});
