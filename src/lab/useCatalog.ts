import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, type ApiClient } from '../api/client';
import type { RunRequest } from '../api/schemas';

const READ_TIMEOUT_MS = 10_000;

export type CatalogState<T> =
  | { readonly status: 'loading' }
  | { readonly status: 'error'; readonly error: ApiError }
  | { readonly status: 'ready'; readonly data: T };

export interface CatalogResource<T> {
  readonly state: CatalogState<T>;
  readonly reload: () => void;
}

function useCatalogResource<T>(request: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<CatalogState<T>>({ status: 'loading' });
  const pending = useRef<AbortController | null>(null);
  const read = useCallback((): Promise<T | undefined> => {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(READ_TIMEOUT_MS)]);
    const fail = (error: unknown): undefined => {
      if (!controller.signal.aborted) {
        setState({ status: 'error', error: error instanceof ApiError ? error : new ApiError('network') });
      }
      return undefined;
    };
    return request(signal).then((data) => {
      if (signal.aborted) return fail(signal.reason);
      setState({ status: 'ready', data });
      return data;
    }, fail);
  }, [request]);

  useEffect(() => {
    let active = true;
    queueMicrotask(() => { if (active) void read(); });
    return () => {
      active = false;
      pending.current?.abort();
    };
  }, [read]);

  const reload = useCallback(() => {
    setState({ status: 'loading' });
    void read();
  }, [read]);
  return useMemo(() => ({ state, reload, read }), [state, reload, read]);
}

/** Failure or retry in one resource leaves the other two alone. */
export function useCatalog(api: ApiClient) {
  const samples = useCatalogResource(api.samples);
  const operators = useCatalogResource(api.operators);
  const server = useCatalogResource(api.limits);
  const limits = server.state.status === 'ready' ? server.state.data : undefined;
  const readLimits = server.read;
  const confirmMedia = useCallback(async (request: RunRequest): Promise<boolean> => {
    if (!limits || (request.reference && limits.mode !== 'local')) return false;
    const latest = await readLimits();
    return JSON.stringify(latest) === JSON.stringify(limits);
  }, [limits, readLimits]);
  return { samples, operators, server, limits, confirmMedia };
}
