import { expect, test } from '@playwright/test';
import model from '../../public/vision-lab.model.json' with { type: 'json' };

for (const width of [320, 1280]) {
  for (const locale of ['en', 'es'] as const) {
    const text = model.locales[locale].messages;
    const classified = text['run.completed'].replace('{operator}', text['operators.nn_classify.name']);

    test(`real photo, pixels and classifier at ${width} px in ${locale}`, async ({ page }) => {
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(error.message));
      await page.setViewportSize({ width, height: 900 });
      await page.goto('/');
      await page.getByLabel('Language').selectOption(locale);
      const photo = page.getByRole('button', {
        name: text['gallery.sample.use'].replace('{title}', text['samples.gravel.title']),
      });
      await photo.focus();
      await page.keyboard.press('Enter');
      const picker = page.getByLabel(text['operatorPanel.operator']);
      const x = page.getByLabel(text['pixel.x']);
      await expect(x).toHaveAttribute('max', '1279'); // wait for the full-width output to load before entering a pixel
      await x.fill('29');
      await x.press('Tab');
      await expect(page.getByLabel(text['pixel.y'])).toBeFocused();
      await expect(x).toHaveValue('29');
      await picker.selectOption('nn_classify');
      await picker.focus();
      await page.keyboard.press('Tab');
      await expect(page.getByText(text['operatorPanel.explain'], { exact: true })).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(page.getByText(text['operators.nn_classify.realPhotos'], { exact: true })).toBeVisible();
      await page.keyboard.press('Tab');
      const repeats = page.getByLabel(text['operatorPanel.repeats']);
      await expect(repeats).toBeFocused();
      await repeats.fill('1');
      await page.keyboard.press('Tab');
      const run = page.getByRole('button', { name: text['operatorPanel.run'], exact: true });
      await expect(run).toBeFocused();
      const creation = page.waitForResponse((res) => res.url().endsWith('/api/v1/experiments') && res.request().method() === 'POST');
      await page.keyboard.press('Enter');

      const response = await creation;
      const expectedMissing = process.env.VISION_LAB_EXPECTED_MISSING_MODEL;
      if (expectedMissing) expect(response.status()).toBe(503);
      if (response.status() === 503) {
        await expect(page.getByRole('alert')).toContainText(
          text['errors.model_missing'].replace('{model}', expectedMissing ?? 'mobilenetv2'),
        );
      } else {
        await expect(page.getByText(classified, { exact: true })).toBeVisible();
        await expect(page.getByText(text['measure.classifierInterpretation'])).toBeVisible();
        const top = page.getByRole('table', { name: text['measure.top5.caption'] });
        await expect(top.getByRole('row')).toHaveCount(6);
        await expect(top.getByRole('row').nth(1)).toContainText('dung beetle');
        const probability = await top.getByRole('row').nth(1).getByRole('cell').last().innerText();
        expect(probability).toMatch(locale === 'es' ? /,\d+ %$/ : /\.\d+ %$/);
        if (process.env.VISION_LAB_CAPTURE_V3 === '1' && width === 1280 && locale === 'en') {
          await top.screenshot({ path: 'docs/screenshots/classify-gravel.png' });
        }
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
      await picker.selectOption('identity');
      await run.click();
      await expect(page.getByText(text['run.completed'].replace('{operator}', text['operators.identity.name']), {
        exact: true,
      })).toBeVisible();
      expect(errors).toEqual([]);
    });
  }
}

for (const width of [320, 1280]) {
  test(`matches a second photo and recovers after refusal and cancellation at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    await page.getByRole('button', { name: /^Open .Strawberries at ISO 12800/ }).click();
    await expect(page.getByText('Finished: No change (copy).', { exact: true })).toBeVisible();
    await page.getByLabel('Choose an operation').selectOption('keypoints_homography');
    await page.getByLabel('Timing repetitions').fill('1');
    const reference = page.getByLabel('Choose a second photo (optional)');
    const run = page.getByRole('button', { name: 'Run', exact: true });
    await reference.setInputFiles('samples/cat.jpg');
    await run.click();
    await expect(page.getByText(/^Too few reliable matches for an alignment/)).toBeVisible();
    await reference.setInputFiles('samples/strawberries-iso125.jpg');
    await page.getByLabel('Timing repetitions').fill('20');
    let releaseUpload = (): void => undefined;
    const upload = new Promise<void>((resolve) => { releaseUpload = resolve; });
    await page.route('**/api/v1/experiments', async (route) => {
      if (route.request().method() === 'POST') await upload;
      await route.continue();
    });
    await run.click();
    await page.getByRole('button', { name: 'Cancel', exact: true }).click();
    await expect(page.getByText(model.locales.en.messages['run.cancelling'], { exact: true })).toBeVisible();
    releaseUpload();
    await expect(page.getByText(model.locales.en.messages['run.cancelled'], { exact: true })).toBeVisible();
    await page.unroute('**/api/v1/experiments');
    await page.getByLabel('Timing repetitions').fill('1');
    await run.click();
    const alignment = page.getByText('Alignment found', { exact: true }).locator('xpath=following-sibling::dd');
    await expect(alignment).toHaveText('Yes');
    await expect(page.getByText('Corner error against the true answer (px)')).toHaveCount(0);
    if (process.env.VISION_LAB_CAPTURE_V3 === '1' && width === 1280) {
      const panes = page.locator('.panes');
      await expect.poll(() => panes.locator('img').evaluateAll((images) =>
        images.every((img) => (img as HTMLImageElement).naturalWidth > 0))).toBe(true);
      await panes.screenshot({ path: 'docs/screenshots/keypoints-photo-pair.png' });
    }
    await page.getByRole('button', { name: 'Remove second photo' }).click();
    await expect(reference).toBeFocused();
    await run.click();
    await expect(page.getByText('Corner error against the true answer (px)')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  });
}
