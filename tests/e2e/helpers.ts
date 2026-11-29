import { expect, type Page } from '@playwright/test';

export interface Watch {
  readonly problems: string[];
}

/** Collect anything a user's browser console would flag: errors, uncaught exceptions, failed requests, CSP. */
export function watchPage(page: Page): Watch {
  const problems: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error' || message.type() === 'warning') problems.push(`console ${message.type()}: ${message.text()}`);
  });
  page.on('pageerror', (error) => problems.push(`pageerror: ${error.message}`));
  page.on('requestfailed', (request) => {
    const reason = request.failure()?.errorText ?? '';
    if (!/ERR_ABORTED/.test(reason)) problems.push(`request failed: ${request.url()} ${reason}`); // aborted = superseded on purpose
  });
  page.on('response', (response) => {
    if (response.status() >= 400) problems.push(`HTTP ${response.status()}: ${response.url()}`);
  });
  return { problems };
}

/** Wait until the inspector has shown its first result, its pixel readout, and every picture has finished loading. */
export async function waitUntilSettled(page: Page): Promise<void> {
  await expect(page.getByRole('button', { name: /^Source\./ })).toBeVisible();
  await expect(page.getByText('Red, green, blue')).toBeVisible(); // the pixel readout arrives after the pictures
  await expect.poll(() => page.evaluate(() => [...document.images].every((image) => image.complete))).toBe(true);
}

export async function openSample(page: Page, titleStart: string, heading = 'Inspector'): Promise<void> {
  await page.getByRole('button', { name: new RegExp(`^Open .${titleStart}`) }).click();
  await expect(page.getByRole('heading', { name: heading, level: 2 })).toBeVisible();
}
