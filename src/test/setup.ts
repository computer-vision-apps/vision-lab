import '@testing-library/jest-dom/vitest';
import { cleanup, configure } from '@testing-library/react';
import { afterEach } from 'vitest';

// Testing Library waits 1,000 ms by default for `findBy*`/`waitFor`. That is a wall-clock window, unrelated to the
// test budget in vite.config.ts, and a busy machine misses it (reproduced with `node tools/under-load.mjs`).
// A passing wait still returns as soon as the element appears; only a genuinely missing element waits this long.
configure({ asyncUtilTimeout: 15_000 });

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});
