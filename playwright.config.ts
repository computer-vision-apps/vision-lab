import { defineConfig } from '@playwright/test';

const PORT = 8765;

// Uses the Microsoft Edge already installed on the machine (no browser download).
// The backend serves the built web app from ./dist, so run `npm run build` first.
export default defineConfig({
  testDir: 'tests/e2e',
  // These bounds detect hangs; they are not performance assertions. With every core busy (tools/under-load.mjs) the
  // default 5 s `expect` window was missed by a video test, and 60 s is not far from the slowest test.
  timeout: 120_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: 'msedge',
    trace: 'off',
  },
  webServer: {
    command: 'node tools/run-python.mjs -m vision_lab',
    url: `http://127.0.0.1:${PORT}/health/ready`,
    // Fresh browser contexts can leave sessions until expiry. Keep spare slots for the entire suite.
    env: { VISION_LAB_PORT: String(PORT), VISION_LAB_STATIC_DIR: 'dist', VISION_LAB_MAX_SESSIONS: '64' },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
