import { act, renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ApiError, type ApiClient } from '../api/client';
import type { ExperimentView, Limits, RunRequest } from '../api/schemas';
import { createTranslator } from '../content/format';
import { bundledContent } from '../content/loader';
import { LIMITS, makeFakeApi } from '../test/fakeApi';
import { describeError } from './errorText';
import { useExperimentRun } from './useExperimentRun';
import { useCatalog } from './useCatalog';
import { usePlayback } from '../features/video/usePlayback';

const request: RunRequest = { operator: 'sobel', parameters: {}, repeats: 1, source: { kind: 'sample', id: 'shapes' } };

describe('server mode', () => {
  it('ignores an older limits response even when the reader does not honor cancellation', async () => {
    const api = makeFakeApi();
    const demo: Limits = { ...LIMITS, mode: 'demo' };
    let release: (limits: Limits) => void = () => undefined;
    const slow = new Promise<Limits>((resolve) => { release = resolve; });
    vi.mocked(api.limits).mockReturnValueOnce(slow).mockResolvedValueOnce(demo);
    const { result } = renderHook(() => useCatalog(api));
    await waitFor(() => expect(api.limits).toHaveBeenCalledTimes(1));
    await act(() => { result.current.server.reload(); return Promise.resolve(); });
    expect(result.current.limits).toEqual(demo);
    expect(vi.mocked(api.limits).mock.calls[0]?.[0]?.aborted).toBe(true);
    await act(async () => { release(LIMITS); await slow; });
    expect(result.current.limits).toEqual(demo);
  });

  it('keeps the reference photo local and requires another action when mode changes', async () => {
    const api = makeFakeApi();
    const photo = new File(['test'], 'reference.png');
    const demo: Limits = { ...LIMITS, mode: 'demo' };
    vi.mocked(api.limits).mockResolvedValueOnce(LIMITS).mockResolvedValueOnce(demo);
    const { result } = renderHook(() => useCatalog(api));
    await waitFor(() => expect(result.current.limits).toEqual(LIMITS));
    await act(async () => expect(await result.current.confirmMedia({ ...request, reference: photo })).toBe(false));
    expect(result.current.limits).toEqual(demo);
    await expect(result.current.confirmMedia({ ...request, reference: photo })).resolves.toBe(false);
    expect(api.limits).toHaveBeenCalledTimes(2);
  });
});

describe('useExperimentRun', () => {
  it('does not POST file bytes when a mode check fails or the user cancels during it', async () => {
    const api = makeFakeApi();
    let allow: (allowed: boolean) => void = () => undefined;
    const slow = new Promise<boolean>((resolve) => { allow = resolve; });
    const confirmMedia = vi.fn().mockResolvedValueOnce(false).mockReturnValueOnce(slow);
    const withFile: RunRequest = { ...request, source: { kind: 'file', file: new File(['test'], 'picture.png') } };
    const { result } = renderHook(() => useExperimentRun(api, { confirmMedia }));
    await act(() => result.current.run(withFile));
    expect(result.current.state).toEqual({ phase: 'idle' });
    let running = Promise.resolve();
    act(() => { running = result.current.run(withFile); });
    act(() => result.current.cancel());
    await act(async () => { allow(true); await running; });
    expect(result.current.state.phase).toBe('cancelled');
    expect(api.createExperiment).not.toHaveBeenCalled();
  });

  it('[RUN-05] ignores a slow earlier run once a newer one has started', async () => {
    const base = makeFakeApi();
    let releaseFirst: (view: ExperimentView) => void = () => undefined;
    const done = await base.experiment((await base.createExperiment(request)).experimentId);
    const api = {
      ...base,
      createExperiment: vi.fn()
        .mockResolvedValueOnce({ experimentId: 'slow' })
        .mockResolvedValueOnce({ experimentId: 'fast' }),
      experiment: vi.fn((id: string) =>
        id === 'slow'
          ? new Promise<ExperimentView>((resolve) => { releaseFirst = resolve; })
          : Promise.resolve({ ...done, experimentId: 'fast', operator: 'canny' }),
      ),
    } as unknown as ApiClient;
    const finished = vi.fn();
    const { result } = renderHook(() => useExperimentRun(api, { pollMs: 1, onFinished: finished }));
    let first: Promise<void> = Promise.resolve();
    act(() => { first = result.current.run(request); });
    await act(() => result.current.run({ ...request, operator: 'canny' }));
    expect(result.current.state).toMatchObject({ phase: 'done', view: { experimentId: 'fast' } });
    await act(async () => {
      releaseFirst({ ...done, experimentId: 'slow' });
      await first;
    });
    expect(result.current.state).toMatchObject({ phase: 'done', view: { experimentId: 'fast' } });
    expect(finished).toHaveBeenCalledTimes(1);
  });

  it('[RUN-06] remembers which operator failed even when nothing was created', async () => {
    const api = makeFakeApi({ behavior: () => new ApiError('invalid_parameter', { name: 'ksize', reason: 'odd' }) });
    const { result } = renderHook(() => useExperimentRun(api, { pollMs: 1 }));
    await act(() => result.current.run(request));
    expect(result.current.state).toMatchObject({ phase: 'error', operator: 'sobel', view: null });
  });

  it('[RUN-06] treats a non-API failure as a network error', async () => {
    const api = { ...makeFakeApi(), createExperiment: vi.fn(() => Promise.reject(new Error('boom'))) } as unknown as ApiClient;
    const { result } = renderHook(() => useExperimentRun(api, { pollMs: 1 }));
    await act(() => result.current.run(request));
    expect(result.current.state).toMatchObject({ phase: 'error', error: { code: 'network' } });
  });

  it('[RUN-04] cancel without a run does nothing and reset returns to idle', async () => {
    const api = makeFakeApi();
    const { result } = renderHook(() => useExperimentRun(api, { pollMs: 1 }));
    act(() => result.current.cancel());
    expect(api.cancel).not.toHaveBeenCalled();
    await act(() => result.current.run(request));
    act(() => result.current.reset());
    expect(result.current.state).toEqual({ phase: 'idle' });
  });

  it('[RUN-04] keeps polling through a rejected cancel request and still reports the outcome', async () => {
    const api = makeFakeApi({ behavior: () => 'hang' });
    vi.mocked(api.cancel).mockRejectedValueOnce(new ApiError('network'));
    const { result } = renderHook(() => useExperimentRun(api, { pollMs: 1 }));
    let running: Promise<void> = Promise.resolve();
    act(() => { running = result.current.run(request); });
    await waitFor(() => expect(result.current.state.phase === 'running' && result.current.state.view).toBeTruthy());
    act(() => result.current.cancel());
    expect(result.current.state).toMatchObject({ phase: 'running', cancelling: true });
    await act(async () => {
      await api.cancel('exp001'); // the real cancel arrives on the next try
      await running;
    });
    expect(result.current.state.phase).toBe('cancelled');
  });

  it('[RUN-04] remembers Cancel while the server is still accepting the input', async () => {
    const base = makeFakeApi({ behavior: () => 'hang' });
    const created = await base.createExperiment(request);
    let returnId: (id: typeof created) => void = () => undefined;
    const api = { ...base, createExperiment: () => new Promise<typeof created>((resolve) => { returnId = resolve; }) };
    const { result } = renderHook(() => useExperimentRun(api, { pollMs: 1 }));
    let pending = Promise.resolve();
    act(() => { pending = result.current.run(request); });
    act(() => result.current.cancel());
    expect(result.current.state).toMatchObject({ phase: 'running', cancelling: true });
    expect(base.cancel).not.toHaveBeenCalled();
    await act(async () => { returnId(created); await pending; });
    expect(base.cancel).toHaveBeenCalledExactlyOnceWith(created.experimentId);
    expect(result.current.state.phase).toBe('cancelled');
  });
});

describe('describeError', () => {
  const { t, has } = createTranslator(bundledContent(), 'en');

  it.each([
    [new ApiError('dimensions_too_large', { width: 9000, height: 9000 }), 'The picture or video is larger than the allowed dimensions.'],
    [new ApiError('duration_too_long', { seconds: 12 }), 'The video is longer than the allowed length.'],
    [new ApiError('resource_limit', { what: 'stored_frames', limit: 90, needed: 120 }), 'A limit was reached: the video would need too many stored frames'],
    [new ApiError('resource_limit', { what: 'mystery' }), 'A limit was reached: .'],
    [new ApiError('forbidden_origin'), 'did not come from the app itself'],
    [new ApiError('unknown_sample'), 'That sample does not exist.'],
    [new ApiError('invalid_parameter', { name: 'corners', reason: 'order' }), 'The setting “corners” is in the wrong order'],
    [new ApiError('invalid_parameter', { name: 7, reason: 9 }), 'The setting “7” .'],
    [new Error('not an api error'), 'Could not reach the Vision Lab server'],
  ])('%s', (error, text) => {
    expect(describeError(error, t, has, 'perspective')).toContain(text);
  });

  it('[RUN-06] uses the operator to name its own settings and appends the reference', () => {
    const error = new ApiError('invalid_parameter', { name: 'high', reason: 'order' }, 422, 'r-1');
    expect(describeError(error, t, has, 'canny')).toBe(
      "The setting “High threshold” is in the wrong order (corners go clockwise from the top-left; Canny's low threshold must be below its high threshold). (Reference: r-1)",
    );
  });
});

describe('usePlayback', () => {
  it('[VID-02] clamps seeking, stays put for an empty clip, and plays only when asked', () => {
    vi.useFakeTimers();
    const { result, rerender } = renderHook(({ total }) => usePlayback(total), { initialProps: { total: 5 } });
    expect(result.current).toMatchObject({ position: 0, playing: false, last: 4 });
    act(() => result.current.seek(99));
    expect(result.current.position).toBe(4);
    act(() => result.current.seek(-3));
    expect(result.current.position).toBe(0);
    act(() => result.current.toggle());
    act(() => { vi.advanceTimersByTime(125 * 10); });
    expect(result.current).toMatchObject({ position: 4, playing: false });
    rerender({ total: 0 });
    expect(result.current).toMatchObject({ position: 0, last: 0 });
    vi.useRealTimers();
  });
});
