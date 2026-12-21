import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { watchPage } from './helpers';

test('[RUN-01] open a sample, run an operation, inspect a pixel and export the manifest', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await expect(page).toHaveTitle('Vision Lab');
  await expect(page.getByRole('heading', { name: 'Choose something to look at' })).toBeVisible();
  const catalogue = JSON.parse(readFileSync('samples/manifest.json', 'utf8')) as { samples: unknown[] };
  await expect(page.getByRole('listitem').filter({ has: page.getByRole('heading', { level: 3 }) })).toHaveCount(catalogue.samples.length);

  await page.getByRole('button', { name: 'Start with shapes' }).click();
  await expect(page.getByRole('button', { name: /^Source\./ })).toBeVisible();
  await page.getByRole('button', { name: 'Find the shapes' }).click();
  await expect(page.getByText('Finished: Contours.')).toBeVisible();
  // circle + rectangle + triangle are found; the three 2-pixel specks fall under the minimum area
  await expect(page.getByRole('table', { name: '3 shapes found' })).toBeVisible();
  await expect(page.getByText(/The outlines mark regions that passed the minimum area/)).toBeVisible();
  await expect(page.getByText('NumPy compared with OpenCV')).toHaveCount(0);

  await page.getByRole('button', { name: /^Source\./ }).click({ position: { x: 40, y: 40 } });
  await expect(page.getByRole('heading', { name: 'Pixel inspector' })).toBeVisible();
  await expect(page.getByLabel('Pixel X (from the left)')).toHaveValue('29');
  await expect(page.locator('dl.kv dd', { hasText: '(29, 29)' })).toBeVisible(); // the readout caught up
  await expect(page.getByText('235, 235, 223', { exact: true })).toBeVisible();
  const source = page.getByRole('button', { name: /^Source\./ });
  await source.press('Enter');
  await expect(page.getByLabel('Pixel X (from the left)')).toHaveValue('29');
  await page.getByLabel('Comparison view').selectOption('single');
  await page.getByRole('radio', { name: 'Result' }).check();
  await expect(source).toBeHidden();
  await page.getByLabel('Zoom', { exact: true }).selectOption('4');
  await expect(page.locator('.pane-frame:visible img')).toHaveCSS('width', '1280px');
  await expect(page.getByLabel('Pixel X (from the left)')).toHaveValue('29');
  await page.screenshot({ path: 'test-results/smoke-inspector.png', fullPage: true });
  await page.getByRole('button', { name: 'Results' }).click();
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Manifest for Contours on Shapes on a gradient' }).click();
  const manifest: unknown = JSON.parse(readFileSync(await (await download).path(), 'utf8'));
  expect(manifest).toMatchObject({
    input: { source: 'sample', name: 'shapes', width: 320, height: 240,
      sha256: createHash('sha256').update(readFileSync('samples/shapes.png')).digest('hex') },
    operator: { id: 'contours', parameters: { threshold: 0, invert: true, min_area: 50 } },
    result: { outputArraySha256: expect.stringMatching(/^[0-9a-f]{64}$/),
      measurements: { shapes: [expect.any(Object), expect.any(Object), expect.any(Object)] } },
  });
  expect(watch.problems).toEqual([]);
});
