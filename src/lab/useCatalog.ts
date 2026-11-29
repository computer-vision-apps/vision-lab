import { useCallback, useEffect, useState } from 'react';
import { ApiError, type ApiClient } from '../api/client';
import type { Limits, OperatorInfo, SampleInfo } from '../api/schemas';

export type CatalogState =
  | { readonly status: 'loading' }
  | { readonly status: 'error'; readonly error: ApiError }
  | {
      readonly status: 'ready';
      readonly operators: readonly OperatorInfo[];
      readonly samples: readonly SampleInfo[];
      readonly limits: Limits;
    };

/** Loads the operator catalog, the samples and the server limits once, with a retry. */
export function useCatalog(api: ApiClient): { state: CatalogState; reload: () => void } {
  const [state, setState] = useState<CatalogState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([api.operators(signal), api.samples(signal), api.limits(signal)]).then(
      ([operators, samples, limits]) => setState({ status: 'ready', operators, samples, limits }),
      (error: unknown) => {
        if (signal.aborted) return;
        setState({ status: 'error', error: error instanceof ApiError ? error : new ApiError('network') });
      },
    );
    return () => controller.abort();
  }, [api, attempt]);

  // The retry button shows the loading state from the event handler, not from inside the effect.
  const reload = useCallback(() => {
    setState({ status: 'loading' });
    setAttempt((n) => n + 1);
  }, []);
  return { state, reload };
}
