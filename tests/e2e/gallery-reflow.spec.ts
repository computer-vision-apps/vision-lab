import { expect, test } from '@playwright/test';

for (const viewport of [{ width: 320, height: 640 }, { width: 1280, height: 800 }]) {
  test(`upload is reachable from the first viewport at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto('/');
    const upload = page.getByRole('link', { name: 'Upload a picture or video' });
    await expect(upload).toBeInViewport();
    await upload.focus();
    await page.keyboard.press('Enter');
    const picker = page.getByLabel('Choose a picture or video');
    await expect(picker).toBeFocused();
    await picker.setInputFiles({ name: 'oops.txt', mimeType: 'text/plain', buffer: Buffer.from('text') });
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(picker).toHaveAttribute('aria-invalid', 'true');
    await picker.setInputFiles('samples/shapes.png');
    await expect(page.getByRole('alert')).toHaveCount(0);
    await page.getByRole('button', { name: 'Open in the inspector' }).focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('heading', { name: 'Inspector', level: 2 })).toBeFocused();
  });
}

for (const language of ['en', 'es']) {
  for (const zoom of [100, 200]) {
    test(`gallery fits 320 px in ${language} at ${zoom}% text`, async ({ page }) => {
      await page.setViewportSize({ width: 320, height: 900 });
      await page.goto('/');
      await page.getByLabel('Language').selectOption(language);
      await expect(page.locator('html')).toHaveAttribute('lang', language);
      await page.evaluate((size) => { document.documentElement.style.fontSize = `${size}%`; }, zoom);
      const cards = page.locator('.sample-grid > li');
      await expect(cards).toHaveCount(20);
      const summaries = cards.locator('summary');
      const opens = cards.getByRole('button');
      await summaries.first().focus();
      for (let index = 0; index < await cards.count(); index += 1) {
        await expect(summaries.nth(index)).toBeFocused();
        await page.keyboard.press('Tab');
        await expect(opens.nth(index)).toBeFocused();
        await page.keyboard.press('Tab');
      }
      const bounds = () => page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
      const overflows = await page.evaluate(() => [...document.body.querySelectorAll<HTMLElement>('*')]
        .filter((el) => el.getBoundingClientRect().right > document.documentElement.clientWidth + 1)
        .slice(0, 12)
        .map((el) => `${el.tagName}.${el.className} ${el.getBoundingClientRect().right}: ${el.textContent?.slice(0, 80)}`));
      expect(await bounds(), overflows.join('\n')).toEqual([320, 320]);
      await summaries.first().focus();
      await page.keyboard.press('Enter');
      await expect(cards.first().locator('details')).toHaveAttribute('open', '');
      expect(await bounds()).toEqual([320, 320]);
    });
  }
}
