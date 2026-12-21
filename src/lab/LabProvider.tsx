import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from 'react';
import type { ApiClient } from '../api/client';
import type { ExperimentView, ParamValues, RunRequest } from '../api/schemas';
import { LabContext, type LabValue, type SourceChoice } from './labContext';
import { NOTHING_SHOWN, rememberFile, shownBy, shownReducer, sourceOf } from './shownResult';
import { useCatalog } from './useCatalog';
import { useExperimentRun } from './useExperimentRun';

interface Props {
  readonly api: ApiClient;
  readonly children: ReactNode;
  readonly pollMs?: number;
}

function toRunSource(source: SourceChoice): RunRequest['source'] {
  return source.kind === 'sample' ? { kind: 'sample', id: source.sample.id } : { kind: 'file', file: source.file };
}

const mediaKind = (choice: SourceChoice): 'image' | 'video' =>
  choice.kind === 'sample' ? choice.sample.kind : choice.mediaKind;

const LOAD_OPERATOR: Record<'image' | 'video', { operator: string; parameters: ParamValues }> = {
  image: { operator: 'identity', parameters: {} },
  video: { operator: 'video_sample', parameters: { every_nth: 3 } },
};

/**
 * The session's results as the server lists them. A failed refresh is not fatal, but it is remembered, so the list is
 * never presented as current when it is not (the rows stay visible, marked as possibly out of date).
 */
function useExperimentList(api: ApiClient) {
  const [experiments, setExperiments] = useState<readonly ExperimentView[]>([]);
  const [listProblem, setListProblem] = useState<{ readonly error: unknown } | null>(null);
  const refreshExperiments = useCallback((): void => {
    api.experiments().then(
      (views) => {
        setExperiments(views);
        setListProblem(null);
      },
      (error: unknown) => setListProblem({ error }),
    );
  }, [api]);
  useEffect(refreshExperiments, [refreshExperiments]);
  return { experiments, listProblem, refreshExperiments };
}

export function LabProvider({ api, children, pollMs }: Props): ReactNode {
  const { samples, operators, server, limits, confirmMedia } = useCatalog(api);
  const { experiments, listProblem, refreshExperiments } = useExperimentList(api);
  const [{ source, preset, current }, dispatch] = useReducer(shownReducer, NOTHING_SHOWN);
  const files = useRef(new Map<string, SourceChoice>());

  const onFinished = useCallback(
    (view: ExperimentView | null, request: RunRequest): void => {
      if (view?.status === 'completed') {
        dispatch({ type: 'finished', view }); // keep showing the last good result while a new run is busy
        rememberFile(files.current, view, request);
      }
      refreshExperiments();
    },
    [refreshExperiments],
  );
  const { state: run, run: start, cancel, reset } = useExperimentRun(api, { pollMs, onFinished, confirmMedia });

  const chooseSource = useCallback(
    (choice: SourceChoice): void => {
      if (choice.kind === 'file' && !limits) return;
      dispatch({ type: 'choose', source: choice });
      void start({ ...LOAD_OPERATOR[mediaKind(choice)], repeats: 1, source: toRunSource(choice) });
    },
    [limits, start],
  );

  const openExperiment = useCallback(
    (view: ExperimentView): void => {
      reset();
      dispatch({ type: 'open', view, source: sourceOf(view, samples.state, files.current) });
    },
    [reset, samples.state],
  );

  const runOperator = useCallback(
    (operator: string, parameters: ParamValues, repeats: number, reference?: File): void => {
      if (source) void start({ operator, parameters, repeats, source: toRunSource(source), reference });
    },
    [source, start],
  );

  const removeExperiment = useCallback(
    async (id: string): Promise<void> => {
      await api.remove(id);
      files.current.delete(id);
      if (shownBy(run) === id) reset(); // its status line and polling describe something that no longer exists
      dispatch({ type: 'removed', id });
      refreshExperiments();
    },
    [api, run, reset, refreshExperiments],
  );

  const value = useMemo<LabValue>(
    () => ({
      api, samples, operators, server, limits, source, chooseSource, run, current, preset, runOperator,
      cancelRun: cancel, experiments, listProblem, refreshExperiments, removeExperiment, openExperiment,
    }),
    [
      api, samples, operators, server, limits, source, chooseSource, run, current, preset, runOperator, cancel,
      experiments, listProblem, refreshExperiments, removeExperiment, openExperiment,
    ],
  );
  return <LabContext.Provider value={value}>{children}</LabContext.Provider>;
}
