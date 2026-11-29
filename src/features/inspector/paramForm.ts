import type { ParamInfo, ParamValues } from '../../api/schemas';

export type Draft = string | boolean;
export type Drafts = Record<string, Draft>;
export type Reason = 'required' | 'range' | 'odd' | 'integer';
export type NumberCheck = { ok: true; value: number } | { ok: false; reason: Reason };

function outOfRange(param: ParamInfo, value: number): boolean {
  return (param.minimum !== null && value < param.minimum) || (param.maximum !== null && value > param.maximum);
}

function numericProblem(param: ParamInfo, value: number): Reason | null {
  if (param.kind === 'int' && !Number.isInteger(value)) return 'integer';
  if (outOfRange(param, value)) return 'range';
  if (param.odd && Math.abs(value) % 2 === 0) return 'odd';
  return null;
}

/** Validate the text typed into a numeric parameter box against the server-declared constraints. */
export function checkNumber(param: ParamInfo, text: string): NumberCheck {
  if (text.trim() === '') return { ok: false, reason: 'required' };
  const value = Number(text);
  const problem = Number.isFinite(value) ? numericProblem(param, value) : 'range';
  return problem ? { ok: false, reason: problem } : { ok: true, value };
}

export function defaultDrafts(params: readonly ParamInfo[], overrides: ParamValues = {}): Drafts {
  const drafts: Drafts = {};
  for (const param of params) {
    const chosen = overrides[param.name] ?? param.default;
    drafts[param.name] = param.kind === 'bool' ? chosen === true : String(chosen);
  }
  return drafts;
}

export interface ParsedDrafts {
  readonly values: ParamValues;
  readonly errors: Record<string, Reason>;
}

type Parsed = { value: number | string | boolean } | { error: Reason };

function parseOne(param: ParamInfo, draft: Draft | undefined): Parsed {
  if (param.kind === 'bool') return { value: draft === true };
  if (param.kind === 'enum') return { value: typeof draft === 'string' ? draft : String(param.default) };
  const check = checkNumber(param, typeof draft === 'string' ? draft : '');
  return check.ok ? { value: check.value } : { error: check.reason };
}

/** Turn drafts into typed values; anything invalid is reported in `errors` and left out of `values`. */
export function parseDrafts(params: readonly ParamInfo[], drafts: Drafts): ParsedDrafts {
  const values: ParamValues = {};
  const errors: Record<string, Reason> = {};
  for (const param of params) {
    const parsed = parseOne(param, drafts[param.name]);
    if ('error' in parsed) errors[param.name] = parsed.error;
    else values[param.name] = parsed.value;
  }
  return { values, errors };
}
