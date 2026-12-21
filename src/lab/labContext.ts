import { createContext, useContext } from 'react';
import type { ApiClient } from '../api/client';
import type { ExperimentView, Limits, OperatorInfo, ParamValues, SampleInfo } from '../api/schemas';
import type { CatalogResource } from './useCatalog';
import type { RunState } from './useExperimentRun';

export type SourceChoice =
  | { readonly kind: 'sample'; readonly sample: SampleInfo }
  | { readonly kind: 'file'; readonly file: File; readonly mediaKind: 'image' | 'video' };

/** The operation and settings of a result the user reopened from Results, so they can adjust it and run it again. */
export interface FormPreset {
  readonly experimentId: string;
  readonly operator: string;
  readonly parameters: ParamValues;
}

/** What the operator form was started from. A different key starts a fresh form. */
export function formKey(source: SourceChoice, preset: FormPreset | null): string {
  const base =
    source.kind === 'sample'
      ? `sample:${source.sample.id}`
      : `file:${source.file.name}:${source.file.size}:${source.file.lastModified}`;
  return preset ? `${base}|${preset.experimentId}` : base;
}

export interface LabValue {
  readonly api: ApiClient;
  readonly samples: CatalogResource<readonly SampleInfo[]>;
  readonly operators: CatalogResource<readonly OperatorInfo[]>;
  readonly server: CatalogResource<Limits>;
  readonly limits: Limits | undefined;
  /** The input that Run uses. Opening a result from Results switches to that result's input when it is known. */
  readonly source: SourceChoice | null;
  readonly chooseSource: (source: SourceChoice) => void;
  readonly run: RunState;
  /** The experiment currently shown in the inspector (latest finished run, or one opened from results). */
  readonly current: ExperimentView | null;
  /** Settings to start the operator form with after a result was reopened; null for a freshly chosen source. */
  readonly preset: FormPreset | null;
  readonly runOperator: (operatorId: string, parameters: ParamValues, repeats: number, reference?: File) => void;
  readonly cancelRun: () => void;
  readonly experiments: readonly ExperimentView[];
  /** Why the last refresh of `experiments` failed; null when the list is as current as the server's answer. */
  readonly listProblem: { readonly error: unknown } | null;
  readonly refreshExperiments: () => void;
  readonly removeExperiment: (id: string) => Promise<void>;
  readonly openExperiment: (view: ExperimentView) => void;
}

export const LabContext = createContext<LabValue | null>(null);

export function useLab(): LabValue {
  const value = useContext(LabContext);
  if (!value) throw new Error('useLab must be used inside <LabProvider>');
  return value;
}
