import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from './api/client';
import { makeFakeApi, SAMPLES } from './test/fakeApi';
import { goTo } from './test/helpers';
import { expectNoAxeViolations, renderApp, serveModel } from './test/render';

describe('gallery', () => {
  it('[GAL-01] lists every sample with provenance and a labelled open button', async () => {
    const { container } = renderApp();
    expect(await screen.findByRole('heading', { name: 'Choose something to look at' })).toBeInTheDocument();
    await screen.findByRole('heading', { name: 'Synthetic (known answer)' });
    expect(screen.getAllByRole('button', { name: /^Open “/ })).toHaveLength(SAMPLES.length);
    const cards = screen.getAllByRole('listitem').filter((item) => item.classList.contains('sample-card'));
    expect(cards).toHaveLength(SAMPLES.length);
    const shapes = cards.find((card) => within(card).queryByRole('heading', { name: 'Shapes on a gradient' }));
    expect(shapes).toBeDefined();
    const card = within(shapes as HTMLElement);
    expect(card.getByRole('img', { name: 'Preview of the sample “Shapes on a gradient”' })).toHaveAttribute('src', '/fake/sample/shapes');
    await userEvent.setup().click(card.getByText('Where this sample comes from'));
    expect(card.getByText('project-generated')).toBeVisible();
    expect(card.getByText('4,321 bytes')).toBeInTheDocument();
    expect(card.getByText('320 × 240 px')).toBeInTheDocument();
    expect(screen.getAllByText('320 × 240 px, 120 frames at 30 fps')).toHaveLength(SAMPLES.filter((s) => s.kind === 'video').length);
    await expectNoAxeViolations(container);
  });

  it('[GAL-07] groups real photos apart from synthetic pictures and credits each photo', async () => {
    const user = userEvent.setup();
    const { container } = renderApp();
    const real = await screen.findByRole('region', { name: 'Real photos (no single right answer)' });
    const synthetic = screen.getByRole('region', { name: 'Synthetic (known answer)' });
    const realCards = within(real).getAllByRole('listitem');
    expect(realCards).toHaveLength(SAMPLES.filter((s) => s.origin === 'real').length);
    expect(within(synthetic).getAllByRole('listitem')).toHaveLength(SAMPLES.filter((s) => s.origin === 'synthetic').length);
    const cat = within(realCards.find((card) => within(card).queryByRole('heading', { name: 'Tabby cat' })) as HTMLElement);
    await user.click(cat.getByText('Where this sample comes from'));
    expect(cat.getByText('A. Photographer')).toBeVisible();
    expect(cat.getByRole('link', { name: 'CC0' })).toHaveAttribute('href', 'https://creativecommons.org/publicdomain/zero/1.0/');
    expect(cat.getByRole('link', { name: 'File page on Wikimedia Commons' })).toHaveAttribute('href', 'https://commons.wikimedia.org/wiki/File:cat.jpg');
    expect(cat.getByText('“cat.jpg” by A. Photographer, CC0, via Wikimedia Commons.')).toBeVisible();
    await expectNoAxeViolations(container);
  });

  it('[GAL-02] explains load failures and recovers when retrying', async () => {
    const api = makeFakeApi();
    vi.mocked(api.samples).mockRejectedValueOnce(new ApiError('network'));
    renderApp({ api });
    expect(await screen.findByRole('alert')).toHaveTextContent('The samples could not be loaded. Could not reach the Vision Lab server');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('heading', { name: 'Synthetic (known answer)' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('[GAL-03] shows the loading state first', () => {
    renderApp();
    expect(within(screen.getByRole('main')).getByRole('status')).toHaveTextContent('Loading the samples…');
    expect(screen.getByText('Checking server mode. Uploads are paused.')).toBeInTheDocument();
  });

  describe('opening your own file', () => {
    const setup = () => userEvent.setup({ applyAccept: false });

    it('[UPL-02] accepts a PNG and hands the file to the server only when asked', async () => {
      const user = setup();
      const { api } = renderApp();
      const input = await screen.findByLabelText('Choose a picture or video');
      const open = screen.getByRole('button', { name: 'Open in the inspector' });
      expect(open).toBeDisabled();
      expect(screen.getByText(/PNG or JPEG up to 10 MB; MP4 or WebM up to 25 MB and 10 seconds/)).toBeInTheDocument();
      await user.upload(input, new File(['png-bytes'], 'photo.PNG', { type: 'image/png' }));
      expect(screen.getByText('Selected: photo.PNG')).toBeInTheDocument();
      expect(api.createExperiment).not.toHaveBeenCalled();
      await user.click(open);
      await waitFor(() => expect(api.createExperiment).toHaveBeenCalledTimes(1));
      const request = vi.mocked(api.createExperiment).mock.calls[0]?.[0];
      expect(request?.operator).toBe('identity');
      expect(request?.source.kind).toBe('file');
      expect(await screen.findByRole('heading', { name: 'Inspector', level: 2 })).toBeInTheDocument();
    });

    it('[UPL-11] shows a file name containing markup as plain text, never as part of the page', async () => {
      const user = setup();
      const { container } = renderApp();
      const name = '<img src=x onerror=alert(1)>.png';
      await user.upload(await screen.findByLabelText('Choose a picture or video'), new File(['png'], name, { type: 'image/png' }));
      expect(screen.getByText(`Selected: ${name}`)).toBeInTheDocument();
      expect(container.querySelector('img[src="x"]')).toBeNull();
    });

    it('[UPL-03] sends videos to the video explorer, and the button says so before it is pressed', async () => {
      const user = setup();
      const { api } = renderApp();
      await user.upload(await screen.findByLabelText('Choose a picture or video'), new File(['x'], 'clip.webm'));
      expect(screen.queryByRole('button', { name: 'Open in the inspector' })).not.toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'Open in the video explorer' }));
      expect(await screen.findByRole('heading', { name: 'Video explorer' })).toBeInTheDocument();
      expect(vi.mocked(api.createExperiment).mock.calls[0]?.[0].operator).toBe('video_sample');
    });

    it('[UPL-04] refuses unsupported types and oversized files before sending anything', async () => {
      const user = setup();
      const { api } = renderApp();
      const input = await screen.findByLabelText('Choose a picture or video');
      await user.upload(input, new File(['x'], 'animation.gif'));
      expect(screen.getByRole('alert')).toHaveTextContent('That file type is not supported');
      expect(screen.getByRole('button', { name: 'Open in the inspector' })).toBeDisabled();
      const big = new File(['x'], 'huge.jpg');
      Object.defineProperty(big, 'size', { value: 11 * 1024 * 1024 });
      await user.upload(input, big);
      expect(screen.getByRole('alert')).toHaveTextContent('That file is larger than the 10 MB limit.');
      const hugeVideo = new File(['x'], 'huge.mp4');
      Object.defineProperty(hugeVideo, 'size', { value: 26 * 1024 * 1024 });
      await user.upload(input, hugeVideo);
      expect(screen.getByRole('alert')).toHaveTextContent('larger than the 25 MB limit');
      expect(api.createExperiment).not.toHaveBeenCalled();
    });
  });
});

describe('shell', () => {
  it('[A11Y-03] moves focus to the new section heading and supports the skip link', async () => {
    const user = userEvent.setup();
    renderApp();
    await screen.findByRole('heading', { name: 'Synthetic (known answer)' });
    expect(document.body).toHaveFocus(); // nothing steals focus on first load
    await goTo(user, 'Results');
    expect(screen.getByRole('heading', { name: 'Results', level: 2 })).toHaveFocus();
    await goTo(user, 'Privacy and help');
    expect(screen.getByRole('heading', { name: 'Privacy and help', level: 2 })).toHaveFocus();
    await user.click(screen.getByRole('link', { name: 'Skip to main content' }));
    expect(screen.getByRole('main')).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Privacy and help' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: 'Results' })).not.toHaveAttribute('aria-current');
  });

  it('[LANG-01] switches language, remembers it, and sets lang and dir on the document', async () => {
    const user = userEvent.setup();
    const first = renderApp();
    await screen.findByRole('heading', { name: 'Synthetic (known answer)' });
    expect(document.documentElement).toHaveAttribute('lang', 'en');
    expect(document.title).toBe('Vision Lab');
    await user.selectOptions(screen.getByLabelText('Language'), 'es');
    expect(await screen.findByRole('heading', { name: 'Elige algo para observar' })).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute('lang', 'es');
    expect(document.documentElement).toHaveAttribute('dir', 'ltr');
    expect(screen.getByLabelText('Idioma')).toHaveValue('es');
    expect(screen.getByRole('button', { name: 'Galería' })).toBeInTheDocument();
    first.unmount();
    renderApp();
    expect(await screen.findByRole('heading', { name: 'Elige algo para observar' })).toBeInTheDocument(); // remembered
    expect(screen.getByRole('button', { name: /^Abrir «Formas sobre un degradado»/ })).toBeInTheDocument();
  });

  it('[LANG-01] survives a blocked localStorage', async () => {
    const original = Storage.prototype.getItem;
    const setItem = Storage.prototype.setItem;
    Storage.prototype.getItem = () => { throw new Error('blocked'); };
    Storage.prototype.setItem = () => { throw new Error('blocked'); };
    try {
      renderApp();
      await userEvent.setup().selectOptions(await screen.findByLabelText('Language'), 'es');
      expect(await screen.findByRole('heading', { name: 'Elige algo para observar' })).toBeInTheDocument();
    } finally {
      Storage.prototype.getItem = original;
      Storage.prototype.setItem = setItem;
    }
  });

  it('[LANG-04] shows the bundled copy with a retry when the content file cannot be loaded', async () => {
    let healthy = false;
    const flaky: typeof fetch = (...args) => (healthy ? serveModel()(...args) : Promise.resolve(new Response('nope', { status: 500 })));
    renderApp({ fetchImpl: flaky });
    expect(await screen.findByText('The text file could not be loaded, so the built-in copy is being shown.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Choose something to look at' })).toBeInTheDocument(); // still fully usable
    healthy = true;
    await userEvent.setup().click(screen.getAllByRole('button', { name: 'Try again' })[0] as HTMLElement);
    await waitFor(() => expect(screen.queryByText(/built-in copy/)).not.toBeInTheDocument());
  });

  it('[LANG-04] falls back to the bundled copy when the served file is not valid content', async () => {
    const duplicate: typeof fetch = () => Promise.resolve(new Response('{"schemaVersion":1,"schemaVersion":1}', { status: 200 }));
    renderApp({ fetchImpl: duplicate });
    expect(await screen.findByText(/built-in copy/)).toBeInTheDocument();
  });

  it('[A11Y-01] has no accessibility violations in the empty shell', async () => {
    const { container } = renderApp();
    await screen.findByRole('heading', { name: 'Synthetic (known answer)' });
    await expectNoAxeViolations(container);
  });
});
