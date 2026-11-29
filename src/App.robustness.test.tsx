/**
 * What the interface does with data the content file does not know (a newer backend, an older text file),
 * with missing values, and with requests that are cancelled or fail. It must stay usable and never show
 * a raw content key.
 */
import { render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from './api/client';
import type { ExperimentView, OperatorInfo, SampleInfo } from './api/schemas';
import { ContentProvider } from './content/ContentProvider';
import { useContent } from './content/context';
import { useLab } from './lab/labContext';
import { makeFakeApi, OPERATORS, SAMPLES } from './test/fakeApi';
import { goTo, loadPaneImages, openSample } from './test/helpers';
import { renderApp, serveModel } from './test/render';

const mysteryOperator: OperatorInfo = {
  id: 'mystery_op', kind: 'image', group: 'pixels',
  params: [
    { name: 'depth', kind: 'int', default: 2, minimum: null, maximum: null, step: null, choices: [], odd: false },
    { name: 'style', kind: 'enum', default: 'plain', minimum: null, maximum: null, step: null, choices: ['plain', 'fancy'], odd: false },
  ],
};
const mysterySample: SampleInfo = { ...(SAMPLES[0] as SampleInfo), id: 'mystery-sample', suggested: { operator: 'no_such_operator', parameters: {} } };
const bareVideo: SampleInfo = { ...(SAMPLES[0] as SampleInfo), id: 'bare-video', kind: 'video', frames: null, fps: null };

function mysteryApi() {
  const api = makeFakeApi();
  vi.mocked(api.operators).mockResolvedValue([...OPERATORS, mysteryOperator]);
  vi.mocked(api.samples).mockResolvedValue([...SAMPLES, mysterySample, bareVideo]);
  return api;
}

describe('unknown items from the server', () => {
  it('[PIX-08] fall back to their identifiers, never to raw content keys', async () => {
    const user = userEvent.setup();
    const api = mysteryApi();
    renderApp({ api });
    expect(await screen.findByRole('heading', { name: 'mystery-sample' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'bare-video' })).toBeInTheDocument();
    expect(screen.queryByText(/samples\.|operators\.|harness\./)).not.toBeInTheDocument();
    await openSample(user, 'mystery-sample');
    await screen.findByRole('button', { name: /^Source\./ });
    expect(screen.getByLabelText('Choose an operation')).toHaveValue('grayscale'); // unknown suggestion: first real operation
    await user.selectOptions(screen.getByLabelText('Choose an operation'), 'mystery_op');
    expect(screen.getByRole('option', { name: 'mystery_op' })).toBeInTheDocument();
    expect(screen.getByLabelText('depth')).toHaveValue(2);
    expect(screen.queryByRole('slider', { name: /depth/ })).not.toBeInTheDocument(); // no range: no slider
    expect(screen.getByRole('option', { name: 'fancy' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try the suggested operation' }));
    expect(await screen.findByText('Finished: Grayscale.')).toBeInTheDocument();
    expect(screen.getByLabelText('Choose an operation')).toHaveValue('grayscale');
  });

  it('[PIX-08] render unexpected measurement shapes and missing timing values sensibly', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const odd = (view: ExperimentView): ExperimentView => ({
      ...view,
      input: { ...view.input, source: 'upload', width: null, height: null, channels: null, dtype: null },
      result: {
        outputDigest: null,
        measurements: {
          brandNewNumber: 7, label: 'text value', tags: ['a', 'b'], nested: { deep: true }, nothing: null,
          numpyVsOpenCV: { maxAbsDiff: 4 }, shapes: [{ index: 0 }, 'not a shape'],
        },
        timing: { repeats: 2, medianMs: null },
      },
    });
    vi.mocked(api.experiment).mockImplementation(async (id) => odd({ ...(await makeFakeApi().experiment('x').catch(() => null)), ...(await baseView(id)) }));
    renderApp({ api });
    await openSample(user, 'Shapes on a gradient');
    await screen.findByRole('button', { name: /^Source\./ });
    expect(screen.getByText('brandNewNumber')).toBeInTheDocument();
    expect(screen.getByText('text value')).toBeInTheDocument();
    expect(screen.getByText('a × b')).toBeInTheDocument();
    expect(screen.getByText(/differs from OpenCV's by more than one grey level/)).toBeInTheDocument();
    expect(screen.getByRole('table', { name: '1 shape found' })).toBeInTheDocument();
    expect(screen.getAllByText('not available').length).toBeGreaterThan(3);
    expect(screen.getByText('Your file', { selector: 'dd' })).toBeInTheDocument();
    expect(screen.getByText('0 × 0 px', { selector: 'dd' })).toBeInTheDocument();
  });

  it('[CMP-06] shows unknown suites, tables, values and pictures by identifier', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    vi.mocked(api.suites).mockRejectedValue(new ApiError('network')); // list unavailable: the current choice still works
    vi.mocked(api.runSuite).mockResolvedValue({
      suite: 'edges', generatedAtUtc: 'x', elapsedSeconds: 1, environment: {},
      tables: [{ id: 'new_table', columns: ['new_col'], rows: [['new_value'], [true]] }],
      gallery: [{ id: 'new_picture', dataUri: 'data:image/png;base64,AA==' }],
    });
    renderApp({ api });
    await goTo(user, 'Comparisons');
    expect(within(screen.getByLabelText('Experiment')).getAllByRole('option')).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'Run the experiment' }));
    expect(await screen.findByRole('table', { name: 'new_table' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'new_col' })).toBeInTheDocument();
    expect(screen.getByText('new_value')).toBeInTheDocument();
    expect(screen.getByText('true')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'new_picture' })).toBeInTheDocument();
    expect(screen.getByText(/with OpenCV , NumPy and Python \./)).toBeInTheDocument(); // unknown versions stay blank, not "undefined"
    vi.mocked(api.runSuite).mockRejectedValueOnce(new Error('weird'));
    await user.click(screen.getByRole('button', { name: 'Run the experiment' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the Vision Lab server');
  });
});

async function baseView(id: string): Promise<ExperimentView> {
  const api = makeFakeApi();
  const { experimentId } = await api.createExperiment({ operator: 'contours', parameters: {}, repeats: 2, source: { kind: 'sample', id: 'shapes' } });
  return { ...(await api.experiment(experimentId)), experimentId: id };
}

describe('sessions that outlive the page', () => {
  it('[RES-05] opens a result from a previous page load even though no source is chosen now', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    await api.createExperiment({ operator: 'sobel', parameters: {}, repeats: 1, source: { kind: 'file', file: new File(['x'], 'a.png') } });
    await api.createExperiment({ operator: 'video_motion', parameters: {}, repeats: 1, source: { kind: 'sample', id: 'moving-blob' } });
    renderApp({ api });
    await goTo(user, 'Results');
    const rows = within(await screen.findByRole('table')).getAllByRole('row').slice(1);
    expect(within(rows[1] as HTMLElement).getByText('Your file')).toBeInTheDocument();
    await user.click(within(rows[1] as HTMLElement).getByRole('button', { name: /^Open/ }));
    expect(await screen.findByText('Choose a source in the gallery to run more operations.')).toBeInTheDocument();
    loadPaneImages();
    expect(screen.getByRole('button', { name: /^Result: Sobel edges/ })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Go to the gallery' }));
    await goTo(user, 'Results');
    await user.click(within(within(screen.getByRole('table')).getAllByRole('row')[1] as HTMLElement).getByRole('button', { name: /^Open/ }));
    expect(await screen.findByRole('heading', { name: 'Video explorer' })).toBeInTheDocument();
    // a sample is always available again, so its result reopens ready to run, with the settings that made it
    expect(screen.queryByText('Choose a source in the gallery to run more operations.')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Choose an operation')).toHaveValue('video_motion');
  });

  it('[RES-12] shows failed and cancelled runs without open or manifest actions', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi({ behavior: () => 'hang' });
    const { experimentId } = await api.createExperiment({ operator: 'canny', parameters: {}, repeats: 1, source: { kind: 'sample', id: 'shapes' } });
    await api.cancel(experimentId);
    renderApp({ api });
    await goTo(user, 'Results');
    const row = within(await screen.findByRole('table')).getAllByRole('row')[1] as HTMLElement;
    expect(within(row).getByText('Cancelled')).toBeInTheDocument();
    expect(within(row).getByText('not available')).toBeInTheDocument();
    expect(within(row).queryByRole('button', { name: /^Open/ })).not.toBeInTheDocument();
    expect(within(row).queryByRole('link')).not.toBeInTheDocument();
  });

  it('[RES-17] keeps working when the results list cannot be refreshed', async () => {
    const api = makeFakeApi();
    vi.mocked(api.experiments).mockRejectedValue(new ApiError('network'));
    renderApp({ api });
    await userEvent.setup().click(await screen.findByRole('button', { name: /^Open .Shapes on a gradient/ }));
    expect(await screen.findByRole('button', { name: /^Source\./ })).toBeInTheDocument();
  });
});

describe('video edge cases', () => {
  it('[VID-08] a plain sampling run has no detection text, and a missing frame list hides the table', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    vi.mocked(api.frames).mockResolvedValueOnce([{ position: 0, index: 0, timeSeconds: 0, measurements: { index: 0 } }]);
    renderApp({ api });
    await openSample(user, 'Moving disc \\(MP4\\)');
    expect(await screen.findByText('0 s into the clip (source frame 0)')).toBeInTheDocument();
    expect(screen.queryByText(/The largest moving blob is centred|No moving blob was found/)).not.toBeInTheDocument();
    await user.click(screen.getByText('Show every frame as a table'));
    expect(screen.queryByRole('columnheader', { name: 'Blob x' })).not.toBeInTheDocument();
    vi.mocked(api.frames).mockRejectedValueOnce(new ApiError('network'));
    await user.click(screen.getByRole('button', { name: 'Track the motion' }));
    await screen.findByText('Finished: Motion detection.');
    await waitFor(() => expect(screen.queryByText('Show every frame as a table')).not.toBeInTheDocument());
  });

  it('[VID-08] labels a video sample without frame metadata by its size alone', async () => {
    renderApp({ api: mysteryApi() });
    const card = (await screen.findByRole('heading', { name: 'bare-video' })).closest('li') as HTMLElement;
    expect(within(card).getByText('320 × 240 px')).toBeInTheDocument();
    expect(within(card).getByText(/^Video/)).toBeInTheDocument();
  });
});

describe('guards', () => {
  it('hooks refuse to work outside their providers', () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    expect(() => renderHook(() => useContent())).toThrow('useContent must be used inside <ContentProvider>');
    expect(() => renderHook(() => useLab())).toThrow('useLab must be used inside <LabProvider>');
    quiet.mockRestore();
  });

  it('[LANG-08] hides the language picker when only one language is available', async () => {
    const single = JSON.parse(await (await serveModel()('x')).text()) as { locales: Record<string, unknown> };
    delete single.locales['es'];
    const fetchImpl: typeof fetch = () => Promise.resolve(new Response(JSON.stringify(single)));
    const { LanguagePicker } = await import('./components/LanguagePicker');
    render(<ContentProvider fetchImpl={fetchImpl}><LanguagePicker /></ContentProvider>);
    expect(screen.getByLabelText('Language')).toBeInTheDocument(); // bundled copy first (two languages)
    await waitFor(() => expect(screen.queryByLabelText('Language')).not.toBeInTheDocument());
  });

  it('does not touch state after unmounting during a content or catalog load', async () => {
    let rejectContent: (reason: unknown) => void = () => undefined;
    const hanging: typeof fetch = (_input, init) =>
      new Promise((_resolve, reject) => {
        rejectContent = reject;
        init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
      });
    const api = makeFakeApi();
    let rejectCatalog: (reason: unknown) => void = () => undefined;
    vi.mocked(api.limits).mockImplementation(() => new Promise((_r, reject) => { rejectCatalog = reject; }));
    const view = renderApp({ api, fetchImpl: hanging });
    view.unmount();
    rejectContent(new Error('late'));
    rejectCatalog(new ApiError('network'));
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(document.body.textContent).toBe('');
  });

  it('[GAL-06] shows an empty gallery honestly and ignores an emptied file picker', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    vi.mocked(api.samples).mockResolvedValue([]);
    renderApp({ api });
    expect(await screen.findByText('No samples are available.')).toBeInTheDocument();
    await user.upload(screen.getByLabelText('Choose a picture or video'), []);
    expect(screen.getByRole('button', { name: 'Open in the inspector' })).toBeDisabled();
  });
});
