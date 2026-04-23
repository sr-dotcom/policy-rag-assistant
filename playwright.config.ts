import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 120_000,
  globalTeardown: './tests/e2e/global-teardown',
  workers: 2,
  outputDir: 'tests/e2e/test-results',
  reporter: [['list']],
  use: {
    browserName: 'chromium',
    slowMo: 100,
    video: 'off',
    trace: 'off',
  },
  projects: [
    {
      name: 'chromium',
      use: { browserName: 'chromium' },
    },
  ],
});
