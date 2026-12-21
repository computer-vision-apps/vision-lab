import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { openSample, waitUntilSettled, watchPage } from './helpers';

const WCAG_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

async function axe(page: Page): Promise<string[]> {
  const result = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
  return result.violations.map((v) => `${v.id} (${v.impact ?? 'n/a'}): ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`);
}

test('[VID-01] video: sample a clip, run motion tracking, scrub frames', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await openSample(page, 'Moving disc \\(MP4\\)', 'Video explorer');
  const slider = page.getByRole('slider', { name: 'Frame timeline' });
  await expect(slider).toHaveAttribute('max', '39'); // 120 frames sampled every 3rd
  await page.getByRole('button', { name: 'Track the motion' }).click();
  await expect(page.getByText('Finished: Motion detection.')).toBeVisible({ timeout: 30_000 });
  await expect(slider).toHaveAttribute('max', '59');
  await slider.fill('30');
  await expect(page.getByText(/The largest moving blob is centred at/)).toBeVisible();
  await expect(page.getByText('Processing speed (busy time)')).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('video-explorer.png'), fullPage: true });
  expect(watch.problems).toEqual([]);
});

test('[CMP-01] comparisons: run the edge suite and read real measured numbers', async ({ page }) => {
  const watch = watchPage(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Comparisons' }).click();
  await page.getByRole('button', { name: 'Run the experiment' }).click();
  const table = page.getByRole('table', { name: 'Edge precision, recall and F1 by noise level' });
  await expect(table).toBeVisible({ timeout: 30_000 });
  await expect(table.getByRole('row')).toHaveCount(11);
  await expect(page.getByRole('img', { name: /Edges found by Canny without blurring/ })).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('comparisons-edges.png'), fullPage: true });
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download the results as JSON' }).click();
  expect((await download).suggestedFilename()).toBe('vision-lab-evaluation-edges.json');
  expect(watch.problems).toEqual([]);
});

test('[RES-13] results: the manifest download is a named attachment', async ({ page }) => {
  await page.goto('/');
  await openSample(page, 'Tilted card');
  await page.getByRole('button', { name: 'Straighten the card' }).click();
  await expect(page.getByText('Finished: Perspective correction.')).toBeVisible();
  await page.getByRole('button', { name: 'Results' }).click();
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: /^Manifest for Perspective correction on Tilted card/ }).click();
  expect((await download).suggestedFilename()).toMatch(/^vision-lab-experiment-[0-9a-f]{8}\.json$/);
  expect(await axe(page)).toEqual([]);
});

test('[A11Y-01] every section passes automated WCAG 2.2 AA checks, including colour contrast, in light and dark', async ({ page }) => {
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Synthetic (known answer)' })).toBeVisible();
    expect(await axe(page), `gallery (${scheme})`).toEqual([]);
    await openSample(page, 'Shapes on a gradient');
    await page.getByRole('button', { name: 'Find the shapes' }).click();
    await expect(page.getByText('Finished: Contours.')).toBeVisible();
    await page.getByText('Show as a table').click();
    expect(await axe(page), `inspector (${scheme})`).toEqual([]);
    if (scheme === 'dark') await page.screenshot({ path: test.info().outputPath('inspector-dark.png'), fullPage: false });
    for (const tab of ['Results', 'Privacy and help']) {
      await page.getByRole('button', { name: tab }).click();
      expect(await axe(page), `${tab} (${scheme})`).toEqual([]);
    }
  }
});

test('[A11Y-02] [PIX-01] keyboard only: reach a sample, run it and move the pixel cursor', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Synthetic (known answer)' })).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main')).toBeFocused();
  const open = page.getByRole('button', { name: /^Open .16 × 16 pattern/ });
  for (let i = 0; i < 200 && !(await open.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press('Tab');
  await expect(open).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Inspector', level: 2 })).toBeFocused();
  await waitUntilSettled(page); // arrow keys only move the cursor once the picture's size is known
  const pane = page.getByRole('button', { name: /^Result:/ });
  await pane.focus();
  const outline = await pane.evaluate((el) => getComputedStyle(el).outlineStyle);
  expect(outline).not.toBe('none'); // the focus indicator is visible
  const x = page.getByLabel('Pixel X (from the left)');
  const before = Number(await x.inputValue());
  await page.keyboard.press('ArrowRight');
  await expect(x).toHaveValue(String(before + 1));
  await page.keyboard.press('Shift+ArrowLeft');
  await expect(x).toHaveValue(String(Math.max(0, before + 1 - 10)));
});

for (const width of [320, 768, 1280]) {
  test(`[A11Y-04] layout reflows at ${width}px without horizontal page scrolling`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    await openSample(page, 'Shapes on a gradient');
    await page.getByRole('button', { name: 'Find the shapes' }).click();
    await expect(page.getByText('Finished: Contours.')).toBeVisible();
    await waitUntilSettled(page); // measure the finished layout, readout included
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    const run = page.getByRole('button', { name: 'Run', exact: true });
    const box = await run.boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(44); // touch target
    await page.screenshot({ path: test.info().outputPath(`inspector-${width}.png`), fullPage: width !== 1280 });
  });
}

test('[A11Y-05] 200% text zoom keeps every control on screen', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/');
  await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
  await openSample(page, 'Shapes on a gradient');
  await expect(page.getByRole('button', { name: 'Run', exact: true })).toBeVisible();
  await waitUntilSettled(page); // measure the finished layout, not whichever intermediate one a slow machine is in
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '';
    document.documentElement.style.zoom = '2';
  });
  await page.getByLabel('Comparison view').selectOption('single');
  await expect(page.getByRole('button', { name: /^Result:/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth))
    .toBeLessThanOrEqual(0);
});

test('[LANG-01] Spanish: the whole interface switches and the choice survives a reload', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Language').selectOption('es');
  await expect(page.getByRole('heading', { name: 'Elige algo para observar' })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Elige algo para observar' })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('gallery-es.png') });
});

test('gallery screenshot for the README', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/');
  await expect(page.getByRole('img', { name: /Preview of the sample/ }).first()).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('gallery.png') });
});
