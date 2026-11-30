import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './api/client';
import { makeFakeApi } from './test/fakeApi';
import { goTo, openImage, openSample } from './test/helpers';
import { expectNoAxeViolations, renderApp } from './test/render';

afterEach(() => {
  vi.useRealTimers();
});

describe('results', () => {
  it('[RES-01] lists the session\'s runs, reopens one and deletes with confirmation', async () => {
    const user = userEvent.setup();
    const { api, container } = renderApp();
    await openImage(user);
    await user.click(screen.getByRole('button', { name: 'Find the shapes' }));
    await screen.findByText('Finished: Contours.');
    await goTo(user, 'Results');
    const table = await screen.findByRole('table', { name: '2 results in this browser' });
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows.map((row) => within(row).getByRole('rowheader').textContent)).toEqual(['Contours', 'No change (copy)']);
    expect(within(rows[0] as HTMLElement).getByText('3 ms (median of 5)')).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'Manifest for Contours on Shapes on a gradient' })).toHaveAttribute('href', '/fake/exp002/manifest');
    await expectNoAxeViolations(container);

    await user.click(within(rows[1] as HTMLElement).getByRole('button', { name: /^Open/ }));
    expect(await screen.findByRole('heading', { name: 'Inspector', level: 2 })).toHaveFocus();
    expect(screen.getByRole('button', { name: /^Result: No change \(copy\)/ })).toBeInTheDocument();

    await goTo(user, 'Results');
    const first = within(screen.getByRole('table')).getAllByRole('row')[1] as HTMLElement;
    await user.click(within(first).getByRole('button', { name: /^Delete/ }));
    await user.click(within(first).getByRole('button', { name: 'Keep' }));
    expect(api.remove).not.toHaveBeenCalled();
    await user.click(within(first).getByRole('button', { name: /^Delete/ }));
    await user.click(within(first).getByRole('button', { name: 'Confirm delete' }));
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith('exp002'));
    expect(await screen.findByRole('table', { name: '1 result in this browser' })).toBeInTheDocument();
  });

  it('[RES-02] says so when there is nothing yet', async () => {
    const user = userEvent.setup();
    renderApp();
    await goTo(user, 'Results');
    expect(screen.getByText(/No results yet/)).toBeInTheDocument();
  });
});

describe('video explorer', () => {
  it('[VID-01] opens a clip, steps through frames and reads each frame\'s numbers', async () => {
    const user = userEvent.setup();
    const { api, container } = renderApp();
    await openSample(user, 'Moving disc \\(MP4\\)');
    expect(await screen.findByRole('heading', { name: 'Video explorer' })).toHaveFocus();
    const slider = await screen.findByRole('slider', { name: 'Frame timeline' });
    expect(vi.mocked(api.createExperiment).mock.calls[0]?.[0]).toMatchObject({ operator: 'video_sample', parameters: { every_nth: 3 } });
    expect(slider).toHaveAttribute('max', '19');
    expect(slider).toHaveAttribute('aria-valuetext', 'Frame 1 of 20');
    expect(screen.getByRole('img', { name: 'Source frame 1 of 20' })).toHaveAttribute('src', '/fake/exp001/source?frame=0');
    expect(await screen.findByText('The largest moving blob is centred at (80, 60).')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Previous frame' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Next frame' }));
    expect(screen.getByRole('img', { name: /^Result frame 2 of 20/ })).toHaveAttribute('src', '/fake/exp001/output?frame=1');
    expect(screen.getByText('0.067 s into the clip (source frame 2)')).toBeInTheDocument();
    fireEvent.change(slider, { target: { value: '4' } });
    expect(screen.getByText('No moving blob was found in this frame.')).toBeInTheDocument();
    fireEvent.change(slider, { target: { value: '19' } });
    expect(screen.getByRole('button', { name: 'Next frame' })).toBeDisabled();
    await user.click(screen.getByText('Show every frame as a table'));
    const table = screen.getByRole('table', { name: '20 frames kept' });
    expect(within(table).getAllByRole('row')).toHaveLength(21);
    expect(within(table).getAllByText('not available').length).toBe(8); // frames 5, 10, 15, 20: no x and no y
    await expectNoAxeViolations(container);
  });

  it('[VID-02] plays from the start, pauses, and stops by itself at the end', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    renderApp();
    await openSample(user, 'Moving disc \\(MP4\\)');
    const slider = await screen.findByRole('slider', { name: 'Frame timeline' });
    await user.click(screen.getByRole('button', { name: 'Play' }));
    expect(screen.getByRole('button', { name: 'Pause' })).toHaveAttribute('aria-pressed', 'true');
    act(() => {
      vi.advanceTimersByTime(400);
    });
    expect(Number((slider as HTMLInputElement).value)).toBeGreaterThanOrEqual(3);
    await user.click(screen.getByRole('button', { name: 'Pause' }));
    const paused = (slider as HTMLInputElement).value;
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect((slider as HTMLInputElement).value).toBe(paused);
    fireEvent.change(slider, { target: { value: '19' } });
    await user.click(screen.getByRole('button', { name: 'Play' })); // at the end: starts again from the first frame
    expect((slider as HTMLInputElement).value).toBe('0');
    act(() => {
      vi.advanceTimersByTime(125 * 25);
    });
    expect((slider as HTMLInputElement).value).toBe('19');
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
  });

  it('[VID-01] runs motion detection with progress and shows speed separately from the clip\'s frame rate', async () => {
    const user = userEvent.setup();
    let release = false;
    const { api } = renderApp({ behavior: (r) => (r.operator === 'video_motion' && !release ? 'hang' : 'complete') });
    await openSample(user, 'Moving disc \\(MP4\\)');
    await screen.findByRole('slider', { name: 'Frame timeline' });
    expect(screen.queryByLabelText('Timing repetitions')).not.toBeInTheDocument(); // one pass per video
    await user.click(screen.getByRole('button', { name: 'Track the motion' }));
    const progress = await screen.findByRole('progressbar');
    expect(progress).toHaveAttribute('max', '10');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(await screen.findByText(/The run was cancelled/)).toBeInTheDocument();
    release = true;
    await user.click(screen.getByRole('button', { name: 'Track the motion' }));
    expect(await screen.findByText('Finished: Motion detection.')).toBeInTheDocument();
    expect(screen.getByText('Processing speed (busy time)')).toBeInTheDocument();
    expect(screen.getByText('100 fps')).toBeInTheDocument();
    expect(screen.getByText('30 fps')).toBeInTheDocument();
    expect(screen.getByText(/It is not the camera's frame rate/)).toBeInTheDocument();
    expect(vi.mocked(api.createExperiment).mock.calls.at(-1)?.[0].parameters).toEqual({
      every_nth: 2, history: 60, var_threshold: 16, open_ksize: 3, min_area: 30,
    });
  });

  it('[VID-03] points images to the inspector and the inspector points videos here', async () => {
    const user = userEvent.setup();
    renderApp();
    await goTo(user, 'Video');
    expect(screen.getByText(/Open a video from the gallery first/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Go to the gallery' }));
    await openSample(user, 'Moving disc \\(WebM\\)');
    await screen.findByRole('slider', { name: 'Frame timeline' });
    await goTo(user, 'Inspector');
    expect(screen.getByText(/This source is a video/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Go to the video explorer' }));
    expect(screen.getByRole('heading', { name: 'Video explorer' })).toBeInTheDocument();
  });
});

describe('comparisons', () => {
  it('[CMP-02] runs a suite and shows provenance, translated tables, pictures and an export link', async () => {
    const user = userEvent.setup();
    const { api, container } = renderApp();
    await goTo(user, 'Comparisons');
    expect(screen.getByRole('heading', { name: 'Comparisons and measurements' })).toHaveFocus();
    const picker = screen.getByLabelText('Experiment');
    await waitFor(() => expect(within(picker).getAllByRole('option')).toHaveLength(6));
    expect(screen.getByText(/Canny edge detection on straight lines at five noise levels/)).toBeInTheDocument();
    await user.selectOptions(picker, 'motion');
    expect(screen.getByText(/stands still for 40 frames/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Run the experiment' }));
    expect(await screen.findByText(/Finished in 0.42 s with OpenCV 4.14.0, NumPy 2.5.4 and Python 3.13.15/)).toBeInTheDocument();
    expect(api.runSuite).toHaveBeenCalledWith('motion');
    expect(screen.getByRole('table', { name: 'Edge precision, recall and F1 by noise level' })).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader', { name: 'Noise (grey levels)' }).length).toBeGreaterThan(0);
    expect(screen.getAllByText('n/a').length).toBeGreaterThan(0);
    expect(screen.getByRole('img', { name: /Edges found by Canny without blurring/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Download the results as JSON' })).toHaveAttribute('href', '/export/motion');
    await expectNoAxeViolations(container);
  });

  it('[CMP-03] explains a busy server', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    vi.mocked(api.runSuite).mockRejectedValueOnce(new ApiError('resource_limit', { what: 'analysis_busy', limit: 1 }, 429));
    renderApp({ api });
    await goTo(user, 'Comparisons');
    await user.click(screen.getByRole('button', { name: 'Run the experiment' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('A limit was reached: another experiment is already running');
  });
});

describe('privacy and help', () => {
  it('states the real limits from the server and the privacy model', async () => {
    const user = userEvent.setup();
    const { container } = renderApp();
    await screen.findByRole('heading', { name: 'Synthetic (known answer)' });
    await goTo(user, 'Privacy and help');
    expect(screen.getByText(/Images up to 10 MB and 4096 pixels on the longest side\. Videos up to 25 MB and 10 seconds, sampled down to at most 90 stored frames\. Up to 12 results/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Everything stays on this computer' })).toBeInTheDocument();
    expect(screen.getByText(/no analytics and no remote services/)).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').some((item) => /Shift/.test(item.textContent ?? ''))).toBe(true);
    await expectNoAxeViolations(container);
  });

  it('says when the limits are unknown', async () => {
    const user = userEvent.setup();
    renderApp({ catalogError: new ApiError('network') });
    await goTo(user, 'Privacy and help');
    expect(screen.getByText("The server's limits could not be loaded.")).toBeInTheDocument();
  });
});
