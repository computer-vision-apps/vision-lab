/**
 * Cross-screen user journeys: what a person does across Gallery, Inspector, Video and Results in one sitting.
 * Each test is one scenario (Given / When / Then). They were written after an exploratory session in a real browser
 * (2026-11-17) found that the screens disagreed about "what is open" once a user went back to an older result.
 */
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from './api/client';
import { goTo, loadPaneImages, openImage, openSample } from './test/helpers';
import { makeFakeApi } from './test/fakeApi';
import { renderApp } from './test/render';

const MP4 = 'Moving disc \\(MP4\\)';
const lastRequest = (api: ReturnType<typeof makeFakeApi>) => vi.mocked(api.createExperiment).mock.calls.at(-1)?.[0];

describe('going back to an earlier result', () => {
  it('[RES-03] a picture result opened while a video is open is shown, with its own settings, and Run uses its picture', async () => {
    // Given: the user found the shapes in a picture, then moved on to a video
    const user = userEvent.setup();
    const { api } = renderApp();
    await openImage(user);
    await user.click(screen.getByRole('button', { name: 'Find the shapes' }));
    await screen.findByText('Finished: Contours.');
    await goTo(user, 'Gallery');
    await openSample(user, MP4);
    await screen.findByText('Finished: Frame sampling.');

    // When: they open the picture result from Results
    await goTo(user, 'Results');
    await user.click(await screen.findByRole('button', { name: 'Open Contours on Shapes on a gradient' }));

    // Then: the inspector shows that result (not "this source is a video") with the settings that produced it
    expect(await screen.findByRole('heading', { name: 'Inspector', level: 2 })).toBeInTheDocument();
    expect(screen.queryByText(/This source is a video/)).not.toBeInTheDocument();
    loadPaneImages();
    expect(screen.getByRole('button', { name: /^Result: Contours/ })).toBeInTheDocument();
    expect(screen.getByLabelText('Choose an operation')).toHaveValue('contours');

    // And: running again works on that picture, not on the video that was open before
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Contours.');
    expect(lastRequest(api)?.source).toEqual({ kind: 'sample', id: 'shapes' });
  });

  it('[RES-04] a video result opened while a picture is open goes to the video explorer and shows its frames', async () => {
    // Given: a video was sampled, then a picture was opened
    const user = userEvent.setup();
    const { api } = renderApp();
    await openSample(user, MP4);
    await screen.findByText('Finished: Frame sampling.');
    await goTo(user, 'Gallery');
    await openImage(user);

    // When: the video result is opened from Results
    await goTo(user, 'Results');
    await user.click(await screen.findByRole('button', { name: 'Open Frame sampling on Moving disc (MP4)' }));

    // Then: the video explorer shows it instead of "open a video first"
    expect(await screen.findByRole('heading', { name: 'Video explorer' })).toBeInTheDocument();
    expect(screen.queryByText(/Nothing to show here yet/)).not.toBeInTheDocument();
    expect(screen.getByLabelText('Choose an operation')).toHaveValue('video_sample');
    await waitFor(() => expect(api.frames).toHaveBeenCalledWith('exp001', expect.anything()));
  });

  it('[RES-05] a sample result from an earlier page load can be adjusted and re-run without visiting the gallery', async () => {
    // Given: a median blur with a 9-pixel window was run before the page was reloaded
    const api = makeFakeApi();
    await api.createExperiment({ operator: 'median_blur', parameters: { ksize: 9 }, repeats: 3, source: { kind: 'sample', id: 'lines-noise' } });
    const user = userEvent.setup();
    renderApp({ api });

    // When: the user opens it from Results
    await goTo(user, 'Results');
    await user.click(await screen.findByRole('button', { name: 'Open Median blur on Noisy lines' }));

    // Then: the form holds the operation and window size that produced it, and Run is available
    expect(await screen.findByRole('heading', { name: 'Inspector', level: 2 })).toBeInTheDocument();
    expect(screen.queryByText('Choose a source in the gallery to run more operations.')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Choose an operation')).toHaveValue('median_blur');
    expect(screen.getByRole('spinbutton', { name: 'Window size' })).toHaveValue(9);

    // And: changing the window and pressing Run uses the same sample with the new value
    await user.clear(screen.getByRole('spinbutton', { name: 'Window size' }));
    await user.type(screen.getByRole('spinbutton', { name: 'Window size' }), '11');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Median blur.');
    expect(lastRequest(api)).toMatchObject({ operator: 'median_blur', parameters: { ksize: 11 }, source: { kind: 'sample', id: 'lines-noise' } });
  });

  it('[RES-06] your own picture can be worked on again from Results while the page is still open', async () => {
    // Given: the user opened their own picture, ran Sobel on it, then looked at a sample
    const user = userEvent.setup({ applyAccept: false });
    const { api } = renderApp();
    const photo = new File(['png-bytes'], 'photo.png', { type: 'image/png' });
    await user.upload(await screen.findByLabelText('Choose a picture or video'), photo);
    await user.click(screen.getByRole('button', { name: 'Open in the inspector' }));
    await screen.findByRole('button', { name: /^Source\./ });
    await user.selectOptions(screen.getByLabelText('Choose an operation'), 'sobel');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Sobel edges.');
    await goTo(user, 'Gallery');
    await openImage(user);

    // When: they reopen the Sobel result and press Run
    await goTo(user, 'Results');
    await user.click(await screen.findByRole('button', { name: 'Open Sobel edges on Your file' }));
    await user.click(await screen.findByRole('button', { name: 'Run' }));

    // Then: the run uses their file again, not the sample that was open
    await screen.findByText('Finished: Sobel edges.');
    expect(lastRequest(api)).toMatchObject({ operator: 'sobel', source: { kind: 'file', file: photo } });
  });

  it('[RES-07] a picture of yours from an earlier page load is shown, and the user is told to choose it again to run more', async () => {
    // Given: the browser no longer holds the file (the page was reloaded)
    const api = makeFakeApi();
    await api.createExperiment({ operator: 'sobel', parameters: {}, repeats: 1, source: { kind: 'file', file: new File(['x'], 'a.png') } });
    const user = userEvent.setup();
    renderApp({ api });

    // When: the result is opened
    await goTo(user, 'Results');
    await user.click(await screen.findByRole('button', { name: 'Open Sobel edges on Your file' }));

    // Then: it is shown, and the app says honestly that the file must be chosen again to run anything else
    expect(await screen.findByText('Choose a source in the gallery to run more operations.')).toBeInTheDocument();
    loadPaneImages();
    expect(screen.getByRole('button', { name: /^Result: Sobel edges/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Run' })).not.toBeInTheDocument();
  });
});

describe('deleting results', () => {
  it('[RES-08] deleting the result on screen removes it from the inspector instead of leaving a broken view', async () => {
    // Given: the contours result is on screen
    const user = userEvent.setup();
    const { api } = renderApp();
    await openImage(user);
    await user.click(screen.getByRole('button', { name: 'Find the shapes' }));
    await screen.findByText('Finished: Contours.');

    // When: the user deletes it in Results and goes back to the inspector
    await goTo(user, 'Results');
    await user.click(screen.getByRole('button', { name: 'Delete Contours on Shapes on a gradient' }));
    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));
    await screen.findByRole('table', { name: '1 result in this session' });
    vi.mocked(api.pixel).mockClear();
    vi.mocked(api.histogram).mockClear();
    await goTo(user, 'Inspector');

    // Then: nothing deleted is shown or requested, and the user is told what to do next
    expect(screen.queryByRole('button', { name: /^Result: Contours/ })).not.toBeInTheDocument();
    expect(screen.queryByText('Finished: Contours.')).not.toBeInTheDocument();
    expect(screen.getByText('No result to show yet. Choose an operation and press Run.')).toBeInTheDocument();
    expect(api.pixel).not.toHaveBeenCalledWith('exp002', expect.anything(), expect.anything());
    expect(api.histogram).not.toHaveBeenCalledWith('exp002', expect.anything(), undefined, expect.anything());
  });

  it('[RES-09] a delete that fails says so and keeps the row', async () => {
    // Given: the server stops answering
    const user = userEvent.setup();
    const { api } = renderApp();
    await openImage(user);
    vi.mocked(api.remove).mockRejectedValueOnce(new ApiError('network'));

    // When: the user confirms a delete
    await goTo(user, 'Results');
    await user.click(await screen.findByRole('button', { name: 'Delete No change (copy) on Shapes on a gradient' }));
    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));

    // Then: they are told it did not happen, and the result is still listed
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The result was not deleted. Could not reach the Vision Lab server. Is it still running?',
    );
    expect(screen.getByRole('table', { name: '1 result in this session' })).toBeInTheDocument();
    expect(within(screen.getByRole('table')).getByRole('button', { name: /^Delete/ })).toBeInTheDocument();
  });
});

describe('results while work is going on', () => {
  it('[RES-10] a run that is still working is listed as working', async () => {
    // Given: a Canny run that takes a long time
    const user = userEvent.setup();
    renderApp({ behavior: (request) => (request.operator === 'canny' ? 'hang' : 'complete') });
    await openImage(user, 'Noisy lines');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText(/^Working…/);

    // When: the user looks at Results
    await goTo(user, 'Results');

    // Then: the run is there, marked as working, with no open or manifest actions yet
    const table = await screen.findByRole('table', { name: '2 results in this session' });
    const row = within(table).getAllByRole('row')[1] as HTMLElement;
    expect(within(row).getByRole('rowheader')).toHaveTextContent('Canny edges');
    expect(within(row).getByText('Working')).toBeInTheDocument();
    expect(within(row).queryByRole('button', { name: /^Open/ })).not.toBeInTheDocument();
  });

  it('[RES-18] when the list cannot be refreshed, Results says so instead of presenting old rows as current', async () => {
    // Given: a result is listed, then the server stops answering (found by killing the real server mid-run, 2026-11-18)
    const user = userEvent.setup();
    const { api } = renderApp();
    await openImage(user);
    await goTo(user, 'Results');
    await screen.findByRole('table', { name: '1 result in this session' });
    vi.mocked(api.experiments).mockRejectedValue(new ApiError('network'));

    // When: the user comes back to Results
    await goTo(user, 'Gallery');
    await goTo(user, 'Results');

    // Then: the rows are marked as possibly out of date, with the reason and a way to try again
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The list could not be refreshed and may be out of date. Could not reach the Vision Lab server. Is it still running?',
    );

    // And: once the server answers again, trying again brings the list up to date and the warning goes away
    vi.mocked(api.experiments).mockResolvedValue([]);
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/No results yet/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('[OPS-06] a server that stops in the middle of a run is reported as unreachable, and Run works again once it is back', async () => {
    // Given: a Canny run is working (the real server was killed at this point in the QA pass, 2026-11-18)
    const user = userEvent.setup();
    const { api } = renderApp({ behavior: (request) => (request.operator === 'canny' ? 'hang' : 'complete') });
    await openImage(user, 'Noisy lines');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText(/^Working…/);

    // When: the server stops answering while the page waits for the result
    vi.mocked(api.experiment).mockRejectedValueOnce(new ApiError('network'));

    // Then: the page says so, and stops claiming that work is going on
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the Vision Lab server. Is it still running?');
    expect(screen.queryByText(/^Working…/)).not.toBeInTheDocument();

    // And: once the server answers again, a new run works without reloading the page
    await user.selectOptions(screen.getByLabelText('Choose an operation'), 'sobel');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    expect(await screen.findByText('Finished: Sobel edges.')).toBeInTheDocument();
  });

  it('[RES-11] the speed of a video run is the speed the user waited for, saving included', async () => {
    // Given: a sampled video whose operator alone ran at 100 frames/s, but 40 frames/s including decoding and saving
    const user = userEvent.setup();
    renderApp();
    await openSample(user, MP4);
    await screen.findByText('Finished: Frame sampling.');

    // When / Then: Results shows the end-to-end figure, not the flattering one
    await goTo(user, 'Results');
    const row = within(await screen.findByRole('table')).getAllByRole('row')[1] as HTMLElement;
    expect(within(row).getByText('40 frames/s, including saving')).toBeInTheDocument();
    expect(within(row).queryByText(/100/)).not.toBeInTheDocument();
  });

  it('[UPL-05] when the very first run fails, the inspector does not claim to be waiting for a result', async () => {
    // Given: the server refuses the file
    const user = userEvent.setup();
    renderApp({ behavior: (request) => (request.operator === 'identity' ? new ApiError('unsupported_media_type', {}, 415) : 'complete') });

    // When: the user opens it
    await openSample(user, 'Shapes on a gradient');

    // Then: the error is shown, and the next step is stated instead of an endless "waiting"
    expect(await screen.findByRole('alert')).toHaveTextContent('This kind of file is not supported.');
    expect(screen.queryByText('Waiting for the first result…')).not.toBeInTheDocument();
    expect(screen.getByText('No result to show yet. Choose an operation and press Run.')).toBeInTheDocument();
  });
});
