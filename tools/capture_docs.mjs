// Capture the documentation screenshots and the README animation from the running app, in Microsoft Edge.
//
//   npm run build && python tools/download_models.py
//   node tools/capture_docs.mjs                  writes docs/screenshots/*.png and .tmp/gif-frames/*.png
//   python tools/make_gif.py .tmp/gif-frames docs/screenshots/vision-lab.gif
//
// It starts its own server on port 8765 (the port the browser tests use; it must be free), drives the real interface
// with real samples, and stops the server when done. Nothing here is faked: every picture is a real result.
import { spawn } from 'node:child_process';
import { mkdirSync, rmSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, expect } from '@playwright/test';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const PORT = 8765;
const BASE = `http://127.0.0.1:${PORT}`;
const SHOTS = join(root, 'docs', 'screenshots');
const FRAMES = join(root, '.tmp', 'gif-frames');

async function waitForServer() {
  for (let i = 0; i < 240; i += 1) {
    try {
      if ((await fetch(`${BASE}/health/ready`)).ok) return;
    } catch {
      // still starting
    }
    await new Promise((done) => setTimeout(done, 250));
  }
  throw new Error('the server did not become ready');
}

/** Wait until every picture in view has loaded (pictures further down the gallery load lazily, when scrolled to). */
async function settled(page) {
  const inViewLoaded = () =>
    page.evaluate(() =>
      [...document.images]
        .filter((image) => {
          const box = image.getBoundingClientRect();
          return box.bottom > 0 && box.top < window.innerHeight;
        })
        .every((image) => image.complete && image.naturalWidth > 0),
    );
  await expect.poll(inViewLoaded, { timeout: 60_000 }).toBe(true);
}

async function open(page, title, heading = 'Inspector') {
  await page.goto('/');
  await page.getByRole('button', { name: new RegExp(`^Open .${title}`) }).click();
  await expect(page.getByRole('heading', { name: heading, level: 2 })).toBeVisible();
  if (heading === 'Inspector') await expect(page.getByText('Red, green, blue')).toBeVisible({ timeout: 60_000 });
  else await expect(page.getByRole('slider', { name: 'Frame timeline' })).toBeVisible({ timeout: 60_000 });
}

async function run(page, operatorName, settings = {}) {
  await page.getByLabel('Choose an operation').selectOption({ label: operatorName });
  for (const [label, value] of Object.entries(settings)) {
    const field = page.getByLabel(label, { exact: true });
    if ((await field.evaluate((el) => el.tagName)) === 'SELECT') await field.selectOption(value);
    else await field.fill(String(value));
  }
  await page.getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.getByText(`Finished: ${operatorName}.`)).toBeVisible({ timeout: 120_000 });
  await settled(page);
}

async function shotOfResults(page, name) {
  await page.locator('.panes').first().scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, -80));
  await page.screenshot({ path: join(SHOTS, `${name}.png`) });
}

async function shotOf(page, selector, name) {
  await page.locator(selector).first().screenshot({ path: join(SHOTS, `${name}.png`) });
}

const lessons = [
  async (page) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Real photos (no single right answer)' })).toBeVisible();
    await page.getByRole('heading', { name: 'Real photos (no single right answer)' }).scrollIntoViewIfNeeded();
    await settled(page);
    await page.screenshot({ path: join(SHOTS, 'gallery-real.png') });
  },
  async (page) => {
    await open(page, 'Handwritten letter in uneven light');
    await run(page, 'Global threshold', { Mode: 'otsu' });
    await shotOfResults(page, 'threshold-global-letter');
    await run(page, 'Adaptive threshold', { 'Block size': 51, Offset: 12 });
    await shotOfResults(page, 'threshold-adaptive-letter');
    await shotOf(page, 'section[aria-labelledby="pixel-heading"], .pixel-readout', 'pixel-readout');
  },
  async (page) => {
    await open(page, 'Strawberries at ISO 12800');
    await run(page, 'Canny edges');
    await shotOfResults(page, 'canny-noisy-strawberries');
    await run(page, 'Median blur', { 'Window size': 5 });
    await shotOfResults(page, 'median-strawberries');
  },
  async (page) => {
    await open(page, 'Chessboards on easels');
    await page.getByRole('button', { name: 'Straighten the left board' }).click();
    await expect(page.getByText('Finished: Perspective correction.')).toBeVisible({ timeout: 60_000 });
    await settled(page);
    await shotOfResults(page, 'perspective-chess');
  },
  async (page) => {
    await open(page, 'Arcade in one-point perspective');
    await run(page, 'Hough lines');
    await shotOfResults(page, 'hough-lines-arcade');
    await open(page, 'Coins on a printed form');
    await page.getByRole('button', { name: 'Find the coins as circles' }).click();
    await expect(page.getByText('Finished: Hough circles.')).toBeVisible({ timeout: 60_000 });
    await settled(page);
    await shotOfResults(page, 'hough-circles-coins');
  },
  async (page) => {
    await open(page, 'Brick wall');
    await run(page, 'Keypoints and homography', { 'Wrong pairs to add': 100 });
    await shotOfResults(page, 'keypoints-brick');
    await shotOf(page, 'section[aria-labelledby="measure-heading"]', 'keypoints-numbers');
  },
  async (page) => {
    await open(page, 'Tabby cat');
    await run(page, 'Colour channel', { Channel: 's' });
    await shotOfResults(page, 'channel-cat');
    await run(page, 'Image classification (MobileNetV2)');
    await shotOfResults(page, 'classify-cat');
    await shotOf(page, 'section[aria-labelledby="measure-heading"]', 'classify-numbers');
  },
  async (page) => {
    await open(page, 'Motorway by day');
    await run(page, 'Object detection (YOLOX-Nano)');
    await shotOfResults(page, 'detect-motorway');
  },
  async (page) => {
    await open(page, 'Motorway traffic', 'Video explorer');
    for (const [operator, name] of [
      ['Motion detection', 'video-motion-motorway'],
      ['Optical flow: tracked points (Lucas–Kanade)', 'flow-lk-motorway'],
      ['Optical flow: every pixel (Farnebäck)', 'flow-farneback-motorway'],
    ]) {
      await run(page, operator, { 'Keep every Nth frame': 3 });
      await page.getByRole('slider', { name: 'Frame timeline' }).fill('20');
      await settled(page);
      await shotOfResults(page, name);
    }
  },
];

async function animation(page) {
  // The README animation, on real photos: straighten a chessboard, then let a network name a cat.
  rmSync(FRAMES, { recursive: true, force: true });
  mkdirSync(FRAMES, { recursive: true });
  let n = 0;
  const frame = async () => page.screenshot({ path: join(FRAMES, `frame-${String(n++).padStart(2, '0')}.png`) });
  const toResult = async () => {
    await settled(page);
    await page.locator('.panes').first().scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollBy(0, -60));
    await settled(page);
  };
  await page.goto('/');
  await page.getByRole('heading', { name: 'Real photos (no single right answer)' }).scrollIntoViewIfNeeded();
  await settled(page);
  await frame();
  await page.getByRole('button', { name: /^Open .Chessboards on easels/ }).click();
  await expect(page.getByText('Red, green, blue')).toBeVisible({ timeout: 60_000 });
  await toResult();
  await frame();
  await page.getByRole('button', { name: 'Straighten the left board' }).click();
  await expect(page.getByText('Finished: Perspective correction.')).toBeVisible({ timeout: 60_000 });
  await toResult();
  await frame();
  await page.goto('/');
  await page.getByRole('button', { name: /^Open .Tabby cat/ }).click();
  await expect(page.getByText('Red, green, blue')).toBeVisible({ timeout: 60_000 });
  await page.getByRole('button', { name: 'Classify the picture' }).click();
  await expect(page.getByText('Finished: Image classification (MobileNetV2).')).toBeVisible({ timeout: 60_000 });
  await toResult();
  await frame();
  await page.getByRole('table', { name: 'Five best classes' }).scrollIntoViewIfNeeded();
  await frame();
}

const server = spawn(process.execPath, [join(root, 'tools', 'run-python.mjs'), '-m', 'vision_lab'], {
  cwd: root,
  env: { ...process.env, VISION_LAB_PORT: String(PORT), VISION_LAB_STATIC_DIR: 'dist' },
  stdio: 'ignore',
});
let failed = false;
try {
  await waitForServer();
  mkdirSync(SHOTS, { recursive: true });
  const browser = await chromium.launch({ channel: 'msedge' });
  for (const lesson of lessons) {
    // A fresh context per lesson: a new session, so the per-session result limit is never reached.
    const context = await browser.newContext({ baseURL: BASE, viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    page.setDefaultTimeout(60_000);
    await lesson(page);
    await context.close();
  }
  const small = await (await browser.newContext({ baseURL: BASE, viewport: { width: 1000, height: 640 } })).newPage();
  await animation(small);
  await browser.close();
  console.log(`screenshots in ${SHOTS}, animation frames in ${FRAMES}`);
} catch (error) {
  failed = true;
  console.error(error);
} finally {
  server.kill('SIGTERM');
}
process.exit(failed ? 1 : 0);
