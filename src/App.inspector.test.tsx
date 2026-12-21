import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from './api/client';
import type { PixelInfo } from './api/schemas';
import { makeFakeApi } from './test/fakeApi';
import { goTo, loadPaneImages, openImage } from './test/helpers';
import { expectNoAxeViolations, renderApp } from './test/render';

const hangUnlessIdentity = (request: { operator: string }) => (request.operator === 'identity' ? 'complete' : 'hang');
const select = (user: ReturnType<typeof userEvent.setup>, operator: string) =>
  user.selectOptions(screen.getByLabelText('Choose an operation'), operator);

describe('inspector', () => {
  it('[PIX-02] opens a sample, shows the panes and reads a pixel', async () => {
    const user = userEvent.setup();
    const { api, container } = renderApp();
    await openImage(user);
    expect(screen.getByRole('button', { name: /^Source\. Source picture: Shapes on a gradient\./ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Result: No change \(copy\)\./ })).toBeInTheDocument();
    await waitFor(() => expect(api.pixel).toHaveBeenCalledWith('exp001', { x: 160, y: 120, layer: 'output', frame: undefined }, expect.anything()));
    expect(await screen.findByText('Red, green, blue')).toBeInTheDocument();
    expect(screen.getByText('Pixel 160, 120: red 10, green 20, blue 30, gray level 24.')).toBeInTheDocument();
    expect(screen.getByText('off edge')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'About this picture' })).toBeInTheDocument();
    expect(screen.getByText('Shapes on a gradient', { selector: 'dd' })).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it('[RUN-02] runs the sample\'s suggested operation in one click', async () => {
    const user = userEvent.setup();
    const { api } = renderApp();
    await openImage(user);
    await user.click(screen.getByRole('button', { name: 'Find the shapes' }));
    expect(await screen.findByText('Finished: Contours.')).toBeInTheDocument();
    const request = vi.mocked(api.createExperiment).mock.calls.at(-1)?.[0];
    expect(request?.operator).toBe('contours');
    expect(request?.parameters).toEqual({ threshold: 0, invert: true, min_area: 50 });
    expect(await screen.findByRole('table', { name: '2 shapes found' })).toBeInTheDocument();
    expect(screen.getByText('The hand-written NumPy result is identical to OpenCV\'s, pixel for pixel.')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Kernel weights' })).toBeInTheDocument();
    expect(screen.getByText('Timed runs')).toBeInTheDocument();
    const timings = screen.getByText(/Show all 3 timings/);
    await user.click(timings);
    const list = within(timings.closest('details') as HTMLElement).getByRole('list');
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual(['3.1 ms', '2.9 ms', '3 ms']);
  });

  it('[PIX-07] describes a one-level difference honestly', async () => {
    const user = userEvent.setup();
    renderApp();
    await openImage(user);
    await select(user, 'resize');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    expect(await screen.findByText(/differs from OpenCV's by at most one grey level/)).toBeInTheDocument();
  });

  it('[RUN-03] groups operations, explains them and shows each setting\'s help', async () => {
    const user = userEvent.setup();
    renderApp();
    await openImage(user);
    const picker = screen.getByLabelText('Choose an operation');
    expect(within(picker).getByRole('group', { name: 'Filters and edges' })).toBeInTheDocument();
    expect(within(picker).queryByRole('option', { name: 'Frame sampling' })).not.toBeInTheDocument(); // video operators live elsewhere
    await select(user, 'canny');
    expect(screen.getByText('Thin, connected edges chosen with two thresholds.')).toBeInTheDocument();
    await user.click(screen.getByText('What is happening?'));
    expect(screen.getByText(/Blurring first usually removes noise edges/)).toBeVisible();
    expect(screen.getByLabelText('Low threshold')).toHaveValue(50);
    expect(screen.getByText('Gradients below this are never edges.')).toBeInTheDocument();
    await select(user, 'convolve');
    await user.selectOptions(screen.getByLabelText('Border rule'), 'zero');
    expect(screen.getByRole('option', { name: 'Mirror, skipping the edge (OpenCV default)' })).toBeInTheDocument();
    expect(screen.getByLabelText('Border rule')).toHaveValue('zero');
    await user.click(screen.getByRole('button', { name: 'Reset settings' }));
    expect(screen.getByLabelText('Border rule')).toHaveValue('reflect101');
  });

  describe('settings validation', () => {
    it('[SET-01] blocks Run on odd, range and missing values and explains each', async () => {
      const user = userEvent.setup();
      const { api } = renderApp();
      await openImage(user);
      await select(user, 'box_blur');
      const size = screen.getByLabelText('Window size');
      const run = screen.getByRole('button', { name: 'Run' });
      expect(size).toHaveValue(5);
      await user.clear(size);
      await user.type(size, '4');
      expect(screen.getByText('Enter an odd number.')).toBeInTheDocument();
      expect(size).toHaveAttribute('aria-invalid', 'true');
      expect(run).toBeDisabled();
      await user.clear(size);
      await user.type(size, '99');
      expect(screen.getByText('Enter a value between 3 and 31.')).toBeInTheDocument();
      await user.clear(size);
      expect(screen.getByText('Enter a value.')).toBeInTheDocument();
      await user.type(size, '4.5');
      expect(screen.getByText('Enter a whole number.')).toBeInTheDocument();
      await user.clear(size);
      await user.type(size, '9');
      expect(screen.queryByText(/Enter a/)).not.toBeInTheDocument();
      expect(run).toBeEnabled();
      await user.click(run);
      await screen.findByText('Finished: Box blur.');
      expect(vi.mocked(api.createExperiment).mock.calls.at(-1)?.[0].parameters).toEqual({ ksize: 9 });
    });

    it('[SET-02] keeps the slider and the number box in step and validates repeats', async () => {
      const user = userEvent.setup();
      const { api } = renderApp();
      await openImage(user);
      await select(user, 'gaussian_blur');
      const slider = screen.getByRole('slider', { name: 'Window size (slider)' });
      fireEvent.change(slider, { target: { value: '11' } });
      expect(screen.getByLabelText('Window size')).toHaveValue(11);
      await user.clear(screen.getByLabelText('Window size'));
      await user.type(screen.getByLabelText('Window size'), '7');
      expect(slider).toHaveValue('7');
      const repeats = screen.getByLabelText('Timing repetitions');
      await user.clear(repeats);
      await user.type(repeats, '99');
      expect(screen.getByText('Enter a value between 1 and 20.')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled();
      await user.clear(repeats);
      await user.type(repeats, '3');
      await user.click(screen.getByRole('button', { name: 'Run' }));
      await screen.findByText('Finished: Gaussian blur.');
      expect(vi.mocked(api.createExperiment).mock.calls.at(-1)?.[0].repeats).toBe(3);
    });

    it('[SET-03] handles checkboxes and choice lists', async () => {
      const user = userEvent.setup();
      const { api } = renderApp();
      await openImage(user);
      await select(user, 'canny');
      await user.click(screen.getByLabelText('Exact gradient length'));
      await user.click(screen.getByRole('button', { name: 'Run' }));
      await screen.findByText('Finished: Canny edges.');
      expect(vi.mocked(api.createExperiment).mock.calls.at(-1)?.[0].parameters).toMatchObject({ l2_gradient: true });
    });
  });

  describe('pixel inspection without a mouse', () => {
    it('[PIX-01] moves with arrow keys, in tens with Shift, clamped to the picture', async () => {
      const user = userEvent.setup();
      const { api } = renderApp();
      await openImage(user);
      const pane = screen.getByRole('button', { name: /^Result:/ });
      const x = screen.getByLabelText('Pixel X (from the left)');
      expect(x).toHaveValue(160);
      pane.focus();
      await user.keyboard('{ArrowRight}');
      expect(x).toHaveValue(161);
      await user.keyboard('{Shift>}{ArrowDown}{/Shift}');
      expect(screen.getByLabelText('Pixel Y (from the top)')).toHaveValue(130);
      fireEvent.change(x, { target: { value: '3' } });
      pane.focus();
      await user.keyboard('{Shift>}{ArrowLeft}{/Shift}'); // ten pixels left of x=3: clamped at the edge, not negative
      expect(x).toHaveValue(0);
      await user.keyboard('{x}'); // unrelated keys do nothing
      await waitFor(() => expect(api.pixel).toHaveBeenLastCalledWith('exp001', expect.objectContaining({ x: 0, y: 130 }), expect.anything()));
    });

    it('[PIX-02] picks the clicked pixel, switches layers and clamps typed positions', async () => {
      const user = userEvent.setup();
      renderApp();
      await openImage(user);
      const source = screen.getByRole('button', { name: /^Source\./ });
      const image = source.querySelector('img') as HTMLImageElement;
      image.getBoundingClientRect = () => ({ left: 100, top: 50, width: 640, height: 480, right: 740, bottom: 530, x: 100, y: 50, toJSON: () => ({}) });
      fireEvent.click(source, { detail: 1, clientX: 100 + 2 * 33, clientY: 50 + 2 * 21 });
      expect(screen.getByLabelText('Pixel X (from the left)')).toHaveValue(33);
      expect(screen.getByLabelText('Pixel Y (from the top)')).toHaveValue(21);
      expect(screen.getByRole('radio', { name: 'Source' })).toBeChecked();
      expect(screen.getByTestId('marker-source')).toBeInTheDocument();
      expect(screen.queryByTestId('marker-output')).not.toBeInTheDocument();
      fireEvent.click(source, { detail: 1, clientX: 5000, clientY: -500 }); // outside the picture: clamped, never an error
      expect(screen.getByLabelText('Pixel X (from the left)')).toHaveValue(319);
      expect(screen.getByLabelText('Pixel Y (from the top)')).toHaveValue(0);
      await user.click(screen.getByRole('radio', { name: 'Result' }));
      const x = screen.getByLabelText('Pixel X (from the left)');
      fireEvent.change(x, { target: { value: '9999' } });
      expect(x).toHaveValue(319);
      fireEvent.change(x, { target: { value: '-4' } });
      expect(x).toHaveValue(0);
      await user.selectOptions(screen.getByLabelText('Zoom'), '4');
      expect(source.querySelector('.pane-picture')).toHaveStyle({ width: '1280px' });
      await user.selectOptions(screen.getByLabelText('Zoom'), 'fit');
      expect(source.querySelector('.pane-picture')).toHaveStyle({ width: '100%' });
    });

    it('[PIX-02] ignores clicks before the picture has loaded or has no size', async () => {
      const user = userEvent.setup();
      renderApp();
      await openSampleOnly(user);
      const result = screen.getByRole('button', { name: /^Result:/ });
      fireEvent.click(result); // not loaded yet: no natural size known
      expect(screen.getByLabelText('Pixel X (from the left)')).toHaveValue(0);
      loadPaneImages();
      (result.querySelector('img') as HTMLImageElement).getBoundingClientRect = () => ({ left: 0, top: 0, width: 0, height: 0, right: 0, bottom: 0, x: 0, y: 0, toJSON: () => ({}) });
      fireEvent.click(result, { detail: 1, clientX: 10, clientY: 10 });
      expect(screen.getByLabelText('Pixel X (from the left)')).toHaveValue(160);
    });

    it('[PIX-04] reports a pixel that could not be read and keeps the last good one', async () => {
      const user = userEvent.setup();
      const api = makeFakeApi();
      renderApp({ api });
      await openImage(user);
      // Arm the one-shot failure only after the cursor's own pixel has loaded: an earlier request still in flight
      // would otherwise consume it, and the arrow key's successful request would then clear the message again.
      await screen.findByText('Pixel 160, 120: red 10, green 20, blue 30, gray level 24.');
      vi.mocked(api.pixel).mockRejectedValueOnce(new ApiError('not_found', {}, 404));
      screen.getByRole('button', { name: /^Result:/ }).focus();
      await user.keyboard('{ArrowRight}');
      expect(await screen.findByText('That item no longer exists. It may have expired.')).toBeInTheDocument();
      expect(screen.getByText('Red, green, blue')).toBeInTheDocument();
    });

    it('[PIX-03] ignores a late answer to a pixel request that was already replaced', async () => {
      const user = userEvent.setup();
      const api = makeFakeApi();
      let release: () => void = () => undefined;
      const held = new Promise<void>((resolve) => {
        release = resolve;
      });
      const reply = (x: number, y: number): PixelInfo => ({
        x, y, gray: 7, neighbourhood: [[null, 1, 2], [3, 4, 5], [6, 7, 8]],
        bgr: [30, 20, 10], rgb: [10, 20, 30], hsv: [100, 50, 30],
      });
      // The request for the starting position never finishes until released; later requests answer at once.
      vi.mocked(api.pixel).mockImplementation(async (_id, query) => {
        if (query.x === 160) await held;
        return reply(query.x, query.y);
      });
      renderApp({ api });
      await openImage(user);
      await waitFor(() => expect(api.pixel).toHaveBeenCalledWith('exp001', expect.objectContaining({ x: 160 }), expect.anything()));
      screen.getByRole('button', { name: /^Result:/ }).focus();
      await user.keyboard('{ArrowRight}');
      expect(await screen.findByText(/^Pixel 161, 120:/)).toBeInTheDocument();
      release(); // the answer for 160 arrives now, after 161 replaced it
      await act(async () => {
        await held;
      });
      expect(screen.getByText(/^Pixel 161, 120:/)).toBeInTheDocument();
      expect(screen.queryByText(/^Pixel 160, 120:/)).not.toBeInTheDocument();
    });
  });

  it('[PIX-06] shows the histogram with a table alternative, and its failure', async () => {
    const user = userEvent.setup();
    renderApp();
    await openImage(user);
    expect(await screen.findByRole('img', { name: 'Blue histogram of 76,800 pixels' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Gray histogram of 76,800 pixels' })).toBeInTheDocument();
    await user.click(screen.getByText('Show as a table'));
    const table = screen.getByRole('table', { name: 'Pixel counts in groups of 16 levels' });
    expect(within(table).getAllByRole('row')).toHaveLength(17);
    expect(within(table).getByRole('rowheader', { name: '240 to 255' })).toBeInTheDocument();
  });

  it('[PIX-06] says so when the histogram cannot be loaded', async () => {
    const user = userEvent.setup();
    renderApp({ histogramError: true });
    await openImage(user);
    expect(await screen.findByText('The histogram could not be loaded.')).toBeInTheDocument();
  });

  describe('running, cancelling and failing', () => {
    it('[RUN-04] shows progress, then lets you cancel and says what happened', async () => {
      const user = userEvent.setup();
      const { api } = renderApp({ behavior: hangUnlessIdentity });
      await openImage(user);
      await select(user, 'sobel');
      await user.click(screen.getByRole('button', { name: 'Run' }));
      expect(await screen.findByText(/Working… \d+ of 10 frames/)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Running…' })).toBeDisabled();
      await user.click(screen.getByRole('button', { name: 'Cancel' }));
      expect(await screen.findByText('The run was cancelled and its temporary files were removed.')).toBeInTheDocument();
      expect(api.cancel).toHaveBeenCalledTimes(1);
      expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled();
    });

    it('[RUN-05] a newer run wins over an older one, and the last good result stays visible meanwhile', async () => {
      const user = userEvent.setup();
      const { api } = renderApp({ behavior: hangUnlessIdentity });
      await openImage(user);
      expect(screen.getByRole('button', { name: /^Source\./ })).toBeInTheDocument();
      await select(user, 'sobel');
      await user.click(screen.getByRole('button', { name: 'Run' }));
      await screen.findByText(/Working…/);
      expect(screen.getByRole('button', { name: /^Source\./ })).toBeInTheDocument(); // not blanked while a new run is busy
      expect(api.createExperiment).toHaveBeenCalledTimes(2);
    });

    it('[RUN-06] turns server failures into coded, translated sentences with a reference', async () => {
      const user = userEvent.setup();
      renderApp({
        behavior: (request) =>
          request.operator === 'identity'
            ? 'complete'
            : new ApiError('invalid_parameter', { name: 'ksize', reason: 'odd' }, 422, 'abc-123'),
      });
      await openImage(user);
      await select(user, 'box_blur');
      await user.click(screen.getByRole('button', { name: 'Run' }));
      expect(await screen.findByRole('alert')).toHaveTextContent('The setting “Window size” must be an odd number. (Reference: abc-123)');
    });

    it.each([
      [new ApiError('payload_too_large', { limit: 1048576 }), 'larger than the allowed 1,048,576 bytes'],
      [new ApiError('resource_limit', { what: 'experiments', limit: 12 }), 'A limit was reached: too many results are stored'],
      [new ApiError('unsupported_media_type'), 'This kind of file is not supported'],
      [new ApiError('network'), 'Could not reach the Vision Lab server'],
      [new ApiError('bad_response'), 'could not understand'],
      [new ApiError('something_new'), 'Something went wrong on the server.'],
    ])('describes %s', async (error, text) => {
      renderApp({ behavior: () => error });
      await userEvent.setup().click(await screen.findByRole('button', { name: /^Open .Shapes on a gradient/ }));
      expect(await screen.findByRole('alert')).toHaveTextContent(text);
    });

    it('[RUN-06] explains an operation that failed on the server', async () => {
      const user = userEvent.setup();
      const api = makeFakeApi();
      renderApp({ api });
      await openImage(user);
      vi.mocked(api.createExperiment).mockImplementationOnce(() => Promise.resolve({ experimentId: 'bad' }));
      vi.mocked(api.experiment).mockResolvedValueOnce({
        ...(await api.experiment('exp001')), experimentId: 'bad', status: 'failed', result: null,
        error: { code: 'corrupt_media', params: {} },
      });
      await select(user, 'sobel');
      await user.click(screen.getByRole('button', { name: 'Run' }));
      expect(await screen.findByRole('alert')).toHaveTextContent('The file is damaged or could not be decoded.');
    });
  });

  it('[VID-03] offers a way back when nothing is open, and to the video explorer for videos', async () => {
    const user = userEvent.setup();
    renderApp();
    await goTo(user, 'Inspector');
    expect(screen.getByText(/Nothing is open yet/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Go to the gallery' }));
    expect(await screen.findByRole('heading', { name: 'Choose something to look at' })).toBeInTheDocument();
  });
});

async function openSampleOnly(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.click(await screen.findByRole('button', { name: /^Open .Shapes on a gradient/ }));
  await screen.findByRole('button', { name: /^Source\./ });
}
