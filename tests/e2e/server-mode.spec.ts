import { expect, test, type Page } from '@playwright/test';
import { limitsSchema } from '../../src/api/schemas';

const demo = process.env.VISION_LAB_MODE === 'demo';
const samplesUrl = '**/api/v1/samples';
const limitsUrl = '**/api/v1/limits';
const publicNotice = /Public demo/;
const localClaim = /Everything is processed on this computer/;

function experimentPosts(page: Page): string[] {
  const posts: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/v1/experiments') {
      posts.push(request.url());
    }
  });
  return posts;
}

test('a sample outage preserves the verified mode and allows independent sample retry', async ({ page }) => {
  let limitsReads = 0;
  await page.route(limitsUrl, (route) => { limitsReads += 1; return route.continue(); });
  await page.route(samplesUrl, (route) => route.fulfill({ status: 503 }));
  await page.goto('/');
  await expect(page.getByText(/The samples could not be loaded/)).toBeVisible();
  const notice = page.getByRole('note').filter({ hasText: publicNotice });
  if (demo) {
    await expect(notice).toBeVisible();
    await expect(page.getByText(localClaim)).toHaveCount(0);
  } else {
    await expect(page.getByText(localClaim)).toBeVisible();
  }
  await expect(page.getByRole('link', { name: 'Upload a picture or video' })).toBeInViewport();
  await expect(page.getByLabel('Choose a picture or video')).toBeVisible();
  await page.getByRole('button', { name: 'Privacy and help' }).click();
  await expect(page.getByRole('heading', {
    name: demo ? 'This is a public demo' : 'Everything stays on this computer',
  })).toBeVisible();
  await page.getByRole('button', { name: 'Gallery' }).click();
  await page.unroute(samplesUrl);
  const readsBeforeRetry = limitsReads;
  const retry = page.getByRole('button', { name: 'Try again' });
  await retry.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Synthetic (known answer)' })).toBeVisible();
  expect(limitsReads).toBe(readsBeforeRetry);
});

test('an unavailable mode uses neutral Spanish copy after reload and keeps uploads paused', async ({ page }) => {
  const posts = experimentPosts(page);
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto('/');
  await page.getByLabel('Language').selectOption('es');
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await page.route(limitsUrl, (route) => route.fulfill({ status: 503 }));
  await page.reload();
  const retry = page.getByRole('button', { name: 'Volver a comprobar el modo del servidor' });
  await expect(retry).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.getByText(/Todo se procesa en este ordenador/)).toHaveCount(0);
  await expect(page.locator('#gallery-file')).toHaveCount(0);
  await page.getByRole('button', { name: 'Privacidad y ayuda' }).click();
  await expect(page.getByRole('heading', { name: 'Modo del servidor sin verificar' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Todo se queda en este ordenador' })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  expect(posts).toEqual([]);
  await page.unroute(limitsUrl);
  await retry.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', {
    name: demo ? 'Esta es una demostración pública' : 'Todo se queda en este ordenador',
  })).toBeVisible();
  expect(posts).toEqual([]);
});

test('a previously opened file is sent again only after a verified mode and a new Run action', async ({ page }) => {
  const posts = experimentPosts(page);
  await page.goto('/');
  await page.locator('#gallery-file').setInputFiles('samples/shapes.png');
  await page.getByRole('button', { name: 'Open in the inspector' }).click();
  await expect(page.getByRole('link', { name: /Download this run's manifest/ })).toBeVisible();
  expect(posts).toHaveLength(1);
  await page.route(limitsUrl, (route) => route.fulfill({ status: 503 }), { times: 1 });
  const run = page.getByRole('button', { name: 'Run', exact: true });
  await run.click();
  const retry = page.getByRole('button', { name: 'Retry server mode' });
  await expect(retry).toBeVisible();
  await expect(run).toHaveCount(0);
  expect(posts).toHaveLength(1);
  await retry.click();
  await expect(run).toBeEnabled();
  expect(posts).toHaveLength(1);
  await run.click();
  await expect.poll(() => posts.length).toBe(2);
  await expect(run).toBeEnabled();
  await page.reload();
  await page.getByRole('button', { name: 'Results' }).click();
  await expect(page.getByRole('link', { name: /Manifest for .* on Your file/ })).toHaveCount(2);
  expect(posts).toHaveLength(2);
});

test('an interrupted mode read from before reload cannot replace the latest policy', async ({ page }) => {
  let release = (): void => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route(limitsUrl, async (route) => {
    const response = await route.fetch();
    const limits = limitsSchema.parse(await response.json());
    await held;
    await route.fulfill({ response, json: { ...limits, mode: demo ? 'local' : 'demo' } });
  }, { times: 1 });
  const read = page.waitForRequest(limitsUrl);
  await page.goto('/');
  await read;
  const pending = page.getByText('Checking server mode. Uploads are paused.');
  await expect(pending).toBeVisible();
  await expect(page.locator('#gallery-file')).toHaveCount(0);
  await page.reload();
  const verified = demo ? page.getByRole('note').filter({ hasText: publicNotice }) : page.getByText(localClaim);
  await expect(verified).toBeVisible();
  release();
  await expect(verified).toBeVisible();
  await expect(page.locator('#gallery-file')).toBeVisible();
});
