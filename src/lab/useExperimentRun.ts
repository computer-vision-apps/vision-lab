import { useCallback, useEffect, useRef, useState, type Dispatch, type RefObject, type SetStateAction } from 'react';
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
  readonly operator: string;
  readonly isCurrent: () => boolean;
  readonly onProgress: (view: ExperimentView) => void;
}

/** Poll until the experiment settles. Returns null if this run was abandoned in the meantime. */
async function pollToEnd({
  api, id, signal, pollMs, operator, isCurrent, onProgress,
}: Polling): Promise<RunState | null> {
  const deadline = Date.now() + MAX_WAIT_MS;
  while (Date.now() <= deadline) {
    const view = await api.experiment(id, signal);
    if (!isCurrent()) return null;
    const outcome = settled(view);
    if (outcome) return outcome;
    onProgress(view);
    await sleep(pollMs, signal);
  }
  return { phase: 'error', error: new ApiError('processing_failed'), view: null, operator };
}

interface Options {
  readonly pollMs?: number;
  readonly confirmMedia?: (request: RunRequest) => Promise<boolean>;
  /** Called once per run that was not abandoned, with the request that started it. */
  readonly onFinished?: (view: ExperimentView | null, request: RunRequest) => void;
}

function viewOf(state: RunState): ExperimentView | null {
  return state.phase === 'idle' || state.phase === 'running' ? null : state.view;
}

interface ActiveRun {
  readonly controller: AbortController;
  id: string | null;
  cancelRequested: boolean;
}

async function createExperiment(
  api: ApiClient, request: RunRequest, pending: ActiveRun, confirm: Options['confirmMedia'],
) {
  if (confirm && (request.source.kind === 'file' || request.reference)) {
    const allowed = await confirm(request);
    if (!allowed || pending.controller.signal.aborted || pending.cancelRequested) return null;
  }
  return api.createExperiment(request, pending.controller.signal);
}

function blocked(pending: ActiveRun): RunState {
  return pending.cancelRequested ? { phase: 'cancelled', view: null } : { phase: 'idle' };
}

function useCancelRequest(
  api: ApiClient, active: RefObject<ActiveRun | null>, setState: Dispatch<SetStateAction<RunState>>,
) {
  return useCallback((pending: ActiveRun): void => {
    if (!pending.id) return;
    api.cancel(pending.id).catch(() => {
      if (active.current !== pending) return;
      pending.cancelRequested = false;
      setState((previous) => (previous.phase === 'running' ? { ...previous, cancelling: false } : previous));
    });
  }, [active, api, setState]);
}

/**
 * Starts an experiment and polls it to a terminal state. Starting another run (or unmounting) abandons
 * the previous one: its late responses are ignored, so a slow old request can never overwrite a newer result.
 */
export function useExperimentRun(api: ApiClient, { pollMs = 150, onFinished, confirmMedia }: Options = {}) {
  const [state, setState] = useState<RunState>({ phase: 'idle' });
  const active = useRef<ActiveRun | null>(null);
  const finished = useRef(onFinished);

  useEffect(() => {
    finished.current = onFinished; // refs are updated in effects, never during render
  }, [onFinished]);
  useEffect(() => () => active.current?.controller.abort(), []);

  const sendCancel = useCancelRequest(api, active, setState);

  const run = useCallback(
    async (request: RunRequest): Promise<void> => {
      active.current?.controller.abort();
      const controller = new AbortController();
      const pending: ActiveRun = { controller, id: null, cancelRequested: false };
      active.current = pending;
      const isCurrent = (): boolean => active.current === pending && !controller.signal.aborted;
      setState({ phase: 'running', view: null, cancelling: false });
      let outcome: RunState | null = null;
      try {
        const created = await createExperiment(api, request, pending, confirmMedia);
        if (!isCurrent()) return;
        if (created) {
          pending.id = created.experimentId;
          if (pending.cancelRequested) sendCancel(pending);
          const onProgress = (view: ExperimentView): void =>
            setState({ phase: 'running', view, cancelling: pending.cancelRequested });
          outcome = await pollToEnd({
            api, id: created.experimentId, signal: controller.signal, pollMs,
            operator: request.operator, isCurrent, onProgress,
          });
        } else {
          outcome = blocked(pending);
        }
      } catch (error) {
        const failure = error instanceof ApiError ? error : new ApiError('network');
        outcome = { phase: 'error', error: failure, view: null, operator: request.operator };
      }
      if (!isCurrent() || outcome === null) return;
      active.current = null;
      setState(outcome);
      finished.current?.(viewOf(outcome), request);
    },
    [api, confirmMedia, pollMs, sendCancel],
  );

  const cancel = useCallback((): void => {
    const pending = active.current;
    if (!pending || pending.cancelRequested) return;
    pending.cancelRequested = true;
    setState((previous) => (previous.phase === 'running' ? { ...previous, cancelling: true } : previous));
    sendCancel(pending);
  }, [sendCancel]);

  const reset = useCallback((): void => {
    active.current?.controller.abort();
    active.current = null;
    setState({ phase: 'idle' });
  }, []);

  return { state, run, cancel, reset };
}
