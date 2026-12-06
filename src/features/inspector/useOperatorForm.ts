import { useMemo, useState } from 'react';
import type { OperatorInfo, ParamValues, SampleInfo } from '../../api/schemas';
import type { FormPreset } from '../../lab/labContext';
import { checkNumber, defaultDrafts, parseDrafts, type Draft, type Drafts } from './paramForm';

const PHOTO_SETTINGS = new Set(['features', 'ratio', 'ransac_px']);

interface Selection {
  readonly operatorId: string;
  readonly drafts: Drafts;
}

/** The operation and settings of a reopened result, if this form offers that operation. */
function reopenedSelection(operators: readonly OperatorInfo[], preset: FormPreset | null): Selection | null {
  const reopened = preset ? operators.find((op) => op.id === preset.operator) : undefined;
  if (!reopened || !preset) return null;
  return { operatorId: reopened.id, drafts: defaultDrafts(reopened.params, preset.parameters) };
}

/** A reopened result's operation and settings come first, then the sample's suggestion, then the first real one. */
function initialSelection(
  operators: readonly OperatorInfo[],
  suggestion: SampleInfo | null,
  preset: FormPreset | null = null,
): Selection {
  return reopenedSelection(operators, preset) ?? suggestedSelection(operators, suggestion);
}

function suggestedSelection(operators: readonly OperatorInfo[], suggestion: SampleInfo | null): Selection {
  const suggested = suggestion ? operators.find((op) => op.id === suggestion.suggested.operator) : undefined;
  const chosen = suggested ?? operators.find((op) => op.id !== 'identity') ?? operators[0];
  if (!chosen) return { operatorId: '', drafts: {} };
  const overrides = suggested ? suggestion?.suggested.parameters : {};
  return { operatorId: chosen.id, drafts: defaultDrafts(chosen.params, overrides) };
}

/** State and validation for the operator picker, its parameter fields and the timing-repeats box. */
export function useOperatorForm(
  operators: readonly OperatorInfo[],
  suggestion: SampleInfo | null,
  { maxRepeats, preset = null, hasReference = false }: {
    maxRepeats: number; preset?: FormPreset | null; hasReference?: boolean;
  },
) {
  const [selection, setSelection] = useState(() => initialSelection(operators, suggestion, preset));
  const [repeatsText, setRepeatsText] = useState('5');
  const base = operators.find((op) => op.id === selection.operatorId);
  const operator = useMemo(
    () => hasReference && base?.id === 'keypoints_homography'
      ? { ...base, params: base.params.filter((param) => PHOTO_SETTINGS.has(param.name)) }
      : base,
    [base, hasReference],
  );
  const parsed = useMemo(
    () => (operator ? parseDrafts(operator.params, selection.drafts) : { values: {}, errors: {} }),
    [operator, selection.drafts],
  );
  const repeats = checkNumber(
    { name: 'repeats', kind: 'int', default: 5, minimum: 1, maximum: maxRepeats, step: 1, choices: [], odd: false },
    repeatsText,
  );

  const choose = (id: string): void => {
    const next = operators.find((op) => op.id === id);
    if (next) setSelection({ operatorId: id, drafts: defaultDrafts(next.params) });
  };
  const change = (name: string, draft: Draft): void =>
    setSelection((previous) => ({ ...previous, drafts: { ...previous.drafts, [name]: draft } }));

  return {
    operator,
    selectedId: selection.operatorId,
    drafts: selection.drafts,
    values: parsed.values,
    errors: parsed.errors,
    hasErrors: Object.keys(parsed.errors).length > 0,
    repeatsText,
    setRepeatsText,
    repeats,
    choose,
    change,
    /** Select the sample's suggested operation and settings; returns them so the caller can run them at once. */
    applySuggestion: (): { operatorId: string; values: ParamValues } | null => {
      const next = initialSelection(operators, suggestion);
      setSelection(next);
      const chosen = operators.find((op) => op.id === next.operatorId);
      return chosen ? { operatorId: chosen.id, values: parseDrafts(chosen.params, next.drafts).values } : null;
    },
  };
}
