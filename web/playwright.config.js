import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 120_000,
  workers: 1,
  use: {
    baseURL: process.env.DEPLOYBRIDGE_TEST_URL || 'http://127.0.0.1:8098',
    browserName: 'chromium',
    video: process.env.DEPLOYBRIDGE_RECORD === '1' ? 'on' : 'off',
    viewport: {width: 1440, height: 1000},
    trace: 'retain-on-failure',
  },
});
