/**
 * User journeys in a real browser against the real server: a person's own files, going back to earlier results,
 * deleting, and refusals. Each test is one scenario; `watchPage` fails it on any console error or failed request.
 */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { openSample, waitUntilSettled, watchPage } from './helpers';

const nav = (page: Page, name: string) => page.getByRole('navigation').getByRole('button', { name, exact: true }).click();
const operation = (page: Page) => page.getByRole('combobox', { name: 'Choose an operation' });
const picker = (page: Page) => page.getByLabel('Choose a picture or video');

test('[RES-14] [UPL-01] your own picture: open it, run an operation, and the manifest identifies your exact file', async ({ page }) => {
  const watch = watchPage(page);
  const bytes = readFileSync('samples/card-perspective.png');
  await page.goto('/');
  await picker(page).setInputFiles({ name: 'holiday.png', mimeType: 'image/png', buffer: bytes });
  await expect(page.getByText('Selected: holiday.png')).toBeVisible();
  await page.getByRole('button', { name: 'Open in the inspector' }).click();
  await waitUntilSettled(page);
  await operation(page).selectOption('canny');
  await page.getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.getByText('Finished: Canny edges.')).toBeVisible();

  await nav(page, 'Results');
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Manifest for Canny edges on Your file' }).click();
  const manifest: unknown = JSON.parse(readFileSync(await (await download).path(), 'utf8'));
  expect(manifest).toMatchObject({
    input: {
      source: 'upload',
      sha256: createHash('sha256').update(bytes).digest('hex'),
      bytes: bytes.length, // the file's size, the same bytes the hash covers
      decodedBytes: 400 * 300 * 3,
    },
    operator: { id: 'canny' },
  });
  expect(watch.problems).toEqual([]);
});

test('[RES-03] going back to a picture result while a video is open shows it, and Run works on that picture', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await openSample(page, 'Shapes on a gradient');
  await page.getByRole('button', { name: 'Find the shapes' }).click();
  await expect(page.getByText('Finished: Contours.')).toBeVisible();
  await waitUntilSettled(page);
  await nav(page, 'Gallery');
  await openSample(page, 'Moving disc \\(MP4\\)', 'Video explorer');
  await expect(page.getByText('Finished: Frame sampling.')).toBeVisible();

  await nav(page, 'Results');
  await page.getByRole('button', { name: 'Open Contours on Shapes on a gradient' }).click();
  await expect(page.getByRole('heading', { name: 'Inspector', level: 2 })).toBeVisible();
  await expect(page.getByText(/This source is a video/)).toHaveCount(0);
  await expect(page.getByRole('table', { name: '3 shapes found' })).toBeVisible();
  await expect(operation(page)).toHaveValue('contours');
  await waitUntilSettled(page);

  await page.getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.getByText('Finished: Contours.')).toBeVisible();
  await waitUntilSettled(page);
  await nav(page, 'Results');
  await expect(page.getByRole('table', { name: '4 results in this browser' })).toBeVisible();
  await expect(page.locator('tbody tr').first()).toContainText('Shapes on a gradient'); // newest first: the picture
  await page.screenshot({ path: test.info().outputPath('results.png'), fullPage: true });
  expect(watch.problems).toEqual([]);
});

test('[RES-08] deleting the result on screen leaves no broken view and no failing requests behind', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await openSample(page, 'Shapes on a gradient');
  await page.getByRole('button', { name: 'Find the shapes' }).click();
  await expect(page.getByText('Finished: Contours.')).toBeVisible();
  await waitUntilSettled(page);

  await nav(page, 'Results');
  await page.getByRole('button', { name: 'Delete Contours on Shapes on a gradient' }).click();
  await page.getByRole('button', { name: 'Confirm delete' }).click();
  await expect(page.getByRole('table', { name: '1 result in this browser' })).toBeVisible();
  await nav(page, 'Inspector');
  await expect(page.getByText('No result to show yet. Choose an operation and press Run.')).toBeVisible();
  await expect(page.getByRole('button', { name: /^Result: Contours/ })).toHaveCount(0);
  expect(watch.problems).toEqual([]); // before the fix: 404s for the deleted result's pixel and histogram
});

test('[UPL-05] a file that is not really a picture is refused with a sentence, and nothing is listed', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await picker(page).setInputFiles({ name: 'holiday.png', mimeType: 'image/png', buffer: Buffer.from('plain text, not a PNG') });
  await page.getByRole('button', { name: 'Open in the inspector' }).click();
  await expect(page.getByRole('alert')).toContainText('This kind of file is not supported.');
  await expect(page.getByText('No result to show yet. Choose an operation and press Run.')).toBeVisible();
  await expect(page.getByText('Waiting for the first result…')).toHaveCount(0);
  await page.screenshot({ path: test.info().outputPath('refused-file.png') });
  await nav(page, 'Results');
  await expect(page.getByText(/No results yet/)).toBeVisible();
  await nav(page, 'Gallery');
  await picker(page).setInputFiles('samples/shapes.png');
  await page.getByRole('button', { name: 'Open in the inspector' }).click();
  await expect(page.getByText('Finished: No change (copy).')).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
  // the refusal itself is the only thing the browser reported
  expect(watch.problems.length).toBeGreaterThan(0);
  expect(watch.problems.filter((p) => !/415/.test(p))).toEqual([]);
});

test('[RES-11] [UPL-03] a clip of your own opens in the video explorer and its frames can be stepped through', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await picker(page).setInputFiles({ name: 'my-clip.webm', mimeType: 'video/webm', buffer: readFileSync('samples/moving-blob-webm.webm') });
  await page.getByRole('button', { name: 'Open in the video explorer' }).click();
  await expect(page.getByRole('heading', { name: 'Video explorer', level: 2 })).toBeVisible();
  await expect(page.getByText('Finished: Frame sampling.')).toBeVisible({ timeout: 30_000 });
  const slider = page.getByRole('slider', { name: 'Frame timeline' });
  await expect(slider).toHaveAttribute('max', '39'); // 120 frames, every 3rd kept
  await slider.fill('20');
  await nav(page, 'Results');
  await expect(page.locator('tbody tr').first()).toContainText('Your file');
  await expect(page.locator('tbody tr').first()).toContainText('frames/s, including saving');
  expect(watch.problems).toEqual([]);
});
