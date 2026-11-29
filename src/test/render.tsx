import { render, type RenderResult } from '@testing-library/react';
import axe from 'axe-core';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { expect } from 'vitest';
import { App } from '../App';
import { ContentProvider } from '../content/ContentProvider';
import { LabProvider } from '../lab/LabProvider';
import { makeFakeApi, type FakeApi, type FakeOptions } from './fakeApi';

const MODEL_TEXT = readFileSync(join(process.cwd(), 'public', 'vision-lab.model.json'), 'utf8');

export const serveModel = (): typeof fetch => () => Promise.resolve(new Response(MODEL_TEXT, { status: 200 }));

interface Options extends FakeOptions {
  fetchImpl?: typeof fetch;
  api?: FakeApi;
}

export function renderApp(options: Options = {}): RenderResult & { api: FakeApi } {
  const api = options.api ?? makeFakeApi(options);
  const result = render(
    <ContentProvider fetchImpl={options.fetchImpl ?? serveModel()}>
      <LabProvider api={api} pollMs={1}>
        <App />
      </LabProvider>
    </ContentProvider>,
  );
  return { ...result, api };
}

export function renderWithContent(ui: ReactElement): RenderResult {
  return render(<ContentProvider fetchImpl={serveModel()}>{ui}</ContentProvider>);
}

/** Run axe on the rendered tree. Colour contrast needs real layout, so it is checked in the browser tests. */
export async function expectNoAxeViolations(container: Element): Promise<void> {
  const { violations } = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html.slice(0, 90)).join(' ; ')}`)).toEqual([]);
}
