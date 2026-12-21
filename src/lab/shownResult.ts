import type { ExperimentView, RunRequest, SampleInfo } from '../api/schemas';
import type { FormPreset, SourceChoice } from './labContext';
import type { CatalogState } from './useCatalog';
import type { RunState } from './useExperimentRun';

/** What the screens show, and what Run uses. The three always change together, so they live in one reducer. */
export interface Shown {
  readonly source: SourceChoice | null;
  readonly preset: FormPreset | null;
  readonly current: ExperimentView | null;
}

export type ShownAction =
  /** A new input from the gallery: nothing of the previous one may stay on screen. */
  | { readonly type: 'choose'; readonly source: SourceChoice }
  /** A result reopened from Results, with the input it came from when the page can still provide it. */
  | { readonly type: 'open'; readonly view: ExperimentView; readonly source: SourceChoice | null }
  /** A run finished successfully: show it, keep the input and the form as they are. */
  | { readonly type: 'finished'; readonly view: ExperimentView }
  /** A result was deleted on the server: stop showing it. */
  | { readonly type: 'removed'; readonly id: string };

export const NOTHING_SHOWN: Shown = { source: null, preset: null, current: null };

export function shownReducer(state: Shown, action: ShownAction): Shown {
  switch (action.type) {
    case 'choose':
      return { source: action.source, preset: null, current: null };
    case 'open': {
      const { view } = action;
      const preset = { experimentId: view.experimentId, operator: view.operator, parameters: view.parameters };
      return { source: action.source, preset, current: view };
    }
    case 'finished':
      return { ...state, current: action.view };
    case 'removed':
      return state.current?.experimentId === action.id ? { ...state, current: null } : state;
  }
}

/** Files the user chose in this page, by the experiments made from them. Bounded: a page holds few of them. */
export const MAX_REMEMBERED_FILES = 64;

export function rememberFile(files: Map<string, SourceChoice>, view: ExperimentView, request: RunRequest): void {
  if (request.source.kind !== 'file') return;
  files.set(view.experimentId, { kind: 'file', file: request.source.file, mediaKind: view.kind });
  const oldest = files.size > MAX_REMEMBERED_FILES ? files.keys().next().value : undefined;
  if (oldest !== undefined) files.delete(oldest);
}

/** The input a result was made from, when this page can still provide it; null when it must be chosen again. */
export function sourceOf(
  view: ExperimentView,
  catalog: CatalogState<readonly SampleInfo[]>,
  files: Map<string, SourceChoice>,
): SourceChoice | null {
  if (view.input.source !== 'sample') return files.get(view.experimentId) ?? null;
  const sample = catalog.status === 'ready' ? catalog.data.find((s) => s.id === view.input.name) : undefined;
  return sample ? { kind: 'sample', sample } : null;
}

/** The experiment a run's status line is about, if any. */
export const shownBy = (run: RunState): string | undefined => (run.phase === 'idle' ? undefined : run.view?.experimentId);
