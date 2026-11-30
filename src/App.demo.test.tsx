import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { LIMITS, makeFakeApi } from './test/fakeApi';
import { goTo } from './test/helpers';
import { expectNoAxeViolations, renderApp } from './test/render';

const BANNER = "Public demo. Don't upload private images. Files are deleted after processing.";

describe('public demo mode', () => {
  it('[DEMO-09] shows the demo banner on every section and says where files go', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    vi.mocked(api.limits).mockResolvedValue({ ...LIMITS, mode: 'demo', retentionMinutes: 20 });
    const { container } = renderApp({ api });
    expect(await screen.findByRole('note')).toHaveTextContent(BANNER);
    expect(screen.getByText(/This is a public demo: files go to the demo server and are deleted after processing\./)).toBeInTheDocument();
    expect(screen.getByText(/processed on the demo server and deleted within 20 minutes/)).toBeInTheDocument();
    for (const tab of ['Inspector', 'Video', 'Results', 'Comparisons', 'Privacy and help']) {
      await goTo(user, tab);
      expect(screen.getByRole('note')).toHaveTextContent(BANNER);
    }
    expect(screen.getByRole('heading', { name: 'This is a public demo' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Everything stays on this computer' })).not.toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it('[DEMO-09] shows no banner when the lab runs on your own computer', async () => {
    renderApp();
    await screen.findByRole('heading', { name: 'Synthetic (known answer)' });
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
    expect(screen.getByText(/Everything is processed on this computer\./)).toBeInTheDocument();
  });
});
