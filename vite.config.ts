import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const API_TARGET = 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // Forward the browser's Host so the API can check it against Origin on writes.
    proxy: {
      '/api': { target: API_TARGET, changeOrigin: false },
      '/health': { target: API_TARGET, changeOrigin: false },
    },
  },
  build: { outDir: 'dist', sourcemap: false },
  test: {
    environment: 'jsdom',
    setupFiles: ['src/test/setup.ts'],
    // Timeouts here detect hangs; they are not performance assertions. Whole-app tests drive real input events
    // through jsdom and were measured 6x slower with every core busy (see tools/under-load.mjs), so the budgets
    // are sized for that, and half the cores are left free so a busy machine is not oversubscribed further.
    // src/test/setup.ts raises Testing Library's own 1 s wait window to match.
    testTimeout: 60_000,
    hookTimeout: 60_000,
    maxWorkers: '50%',
    include: ['src/**/*.test.{ts,tsx}', 'tests/unit/**/*.test.{ts,tsx}'],
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.test.{ts,tsx}', 'src/test/**', 'src/main.tsx', 'src/**/*.d.ts'],
      reporter: ['text-summary', 'json-summary', 'html'],
      thresholds: { statements: 90, branches: 90, functions: 90, lines: 90 },
    },
  },
});
