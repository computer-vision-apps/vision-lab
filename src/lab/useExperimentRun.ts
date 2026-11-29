import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, type ApiClient } from '../api/client';
import type { ExperimentView, RunRequest } from '../api/schemas';

export type RunState =
  | { readonly phase: 'idle' }
  | { readonly phase: 'running'; readonly view: ExperimentView | null; readonly cancelling: boolean }
  | { readonly phase: 'done'; readonly view: ExperimentView }
  | { readonly phase: 'cancelled'; readonly view: ExperimentView | null }
  | {
      readonly phase: 'error';
      readonly error: ApiError;
      readonly view: ExperimentView | null;
      /** The operator that was asked for, known even when the server refused before creating anything. */
      readonly operator: string;
    };

const MAX_WAIT_MS = 10 * 60 * 1000;

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, { once: true });
  });
}

/** The state a polled view settles into, or null while it is still queued or processing. */
function settled(view: ExperimentView): RunState | null {
  if (view.status === 'completed') return { phase: 'done', view };
  if (view.status === 'cancelled') return { phase: 'cancelled', view };
  if (view.status === 'failed') {
    const error = new ApiError(view.error?.code ?? 'internal_error', view.error?.params ?? {});
    return { phase: 'error', error, view, operator: view.operator };
  }
  return null;
}

interface Polling {
  readonly api: ApiClient;
  readonly id: string;
  readonly signal: AbortSignal;
  readonly pollMs: number;
  readonly isCurrent: () => boolean;
  readonly onProgress: (view: ExperimentView) => void;
}

/** Poll until the experiment settles. Returns null if this run was abandoned in the meantime. */
async function pollToEnd({ api, id, signal, pollMs, isCurrent, onProgress }: Polling): Promise<RunState | null> {
  const deadline = Date.now() + MAX_WAIT_MS;
  while (Date.now() <= deadline) {
    const view = await api.experiment(id, signal);
    if (!isCurrent()) return null;
    const outcome = settled(view);
    if (outcome) return outcome;
    onProgress(view);
    await sleep(pollMs, signal);
  }
  return { phase: 'error', error: new ApiError('processing_failed'), view: null, operator: '' };
}

interface Options {
  readonly pollMs?: number;
  /** Called once per run that was not abandoned, with the request that started it. */
  readonly onFinished?: (view: ExperimentView | null, request: RunRequest) => void;
}

function viewOf(state: RunState): ExperimentView | null {
  return state.phase === 'idle' || state.phase === 'running' ? null : state.view;
}

/**
 * Starts an experiment and polls it to a terminal state. Starting another run (or unmounting) abandons
 * the previous one: its late responses are ignored, so a slow old request can never overwrite a newer result.
 */
export function useExperimentRun(api: ApiClient, { pollMs = 150, onFinished }: Options = {}) {
  const [state, setState] = useState<RunState>({ phase: 'idle' });
  const generation = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const activeId = useRef<string | null>(null);
  const finished = useRef(onFinished);

  useEffect(() => {
    finished.current = onFinished; // refs are updated in effects, never during render
  }, [onFinished]);
  useEffect(() => () => controller.current?.abort(), []);

  const run = useCallback(
    async (request: RunRequest): Promise<void> => {
      controller.current?.abort();
      const mine = ++generation.current;
      const abort = (controller.current = new AbortController());
      const isCurrent = (): boolean => generation.current === mine && !abort.signal.aborted;
      setState({ phase: 'running', view: null, cancelling: false });
      let outcome: RunState | null = null;
      try {
        const { experimentId } = await api.createExperiment(request, abort.signal);
        activeId.current = experimentId;
        const onProgress = (view: ExperimentView): void =>
          setState((previous) => ({ phase: 'running', view, cancelling: previous.phase === 'running' && previous.cancelling }));
        outcome = await pollToEnd({ api, id: experimentId, signal: abort.signal, pollMs, isCurrent, onProgress });
      } catch (error) {
        const failure = error instanceof ApiError ? error : new ApiError('network');
        outcome = { phase: 'error', error: failure, view: null, operator: request.operator };
      }
      if (!isCurrent() || outcome === null) return;
      if (outcome.phase === 'error' && !outcome.operator) outcome = { ...outcome, operator: request.operator };
      setState(outcome);
      finished.current?.(viewOf(outcome), request);
    },
    [api, pollMs],
  );

  const cancel = useCallback((): void => {
    const id = activeId.current;
    if (!id) return;
    setState((previous) => (previous.phase === 'running' ? { ...previous, cancelling: true } : previous));
    api.cancel(id).catch(() => undefined); // the polling loop reports the outcome either way
  }, [api]);

  const reset = useCallback((): void => {
    generation.current += 1;
    controller.current?.abort();
    setState({ phase: 'idle' });
  }, []);

  return { state, run, cancel, reset };
}
