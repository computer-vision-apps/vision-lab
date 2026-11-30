import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { openSample, watchPage } from './helpers';

test('[RUN-01] open a sample, run an operation, inspect a pixel and export the manifest', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await expect(page).toHaveTitle('Vision Lab');
  await expect(page.getByRole('heading', { name: 'Choose something to look at' })).toBeVisible();
  const catalogue = JSON.parse(readFileSync('samples/manifest.json', 'utf8')) as { samples: unknown[] };
  await expect(page.getByRole('listitem').filter({ has: page.getByRole('heading', { level: 3 }) })).toHaveCount(catalogue.samples.length);

  await openSample(page, 'Shapes on a gradient');
  await expect(page.getByRole('button', { name: /^Source\./ })).toBeVisible();
  await page.getByRole('button', { name: 'Find the shapes' }).click();
  await expect(page.getByText('Finished: Contours.')).toBeVisible();
  // circle + rectangle + triangle are found; the three 2-pixel specks fall under the minimum area
  await expect(page.getByRole('table', { name: '3 shapes found' })).toBeVisible();
  await expect(page.getByText('NumPy compared with OpenCV')).toHaveCount(0);

  await page.getByRole('button', { name: /^Source\./ }).click({ position: { x: 40, y: 40 } });
  await expect(page.getByRole('heading', { name: 'Pixel inspector' })).toBeVisible();
  await expect(page.getByLabel('Pixel X (from the left)')).toHaveValue('29');
  await expect(page.locator('dl.kv dd', { hasText: '(29, 29)' })).toBeVisible(); // the readout caught up
  await page.screenshot({ path: 'test-results/smoke-inspector.png', fullPage: true });
  await page.getByRole('button', { name: 'Results' }).click();
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Manifest for Contours on Shapes on a gradient' }).click();
  const manifest: unknown = JSON.parse(readFileSync(await (await download).path(), 'utf8'));
  expect(manifest).toMatchObject({
    input: { source: 'sample', name: 'shapes' },
    operator: { id: 'contours' },
    result: { outputArraySha256: expect.stringMatching(/^[0-9a-f]{64}$/) },
  });
  expect(watch.problems).toEqual([]);
});
