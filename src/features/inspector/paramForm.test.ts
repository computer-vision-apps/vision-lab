import { describe, expect, it } from 'vitest';
import type { ParamInfo } from '../../api/schemas';
import { checkNumber, defaultDrafts, parseDrafts } from './paramForm';

const odd: ParamInfo = { name: 'k', kind: 'int', default: 5, minimum: 3, maximum: 31, step: 2, choices: [], odd: true };
const real: ParamInfo = { name: 's', kind: 'float', default: 0.5, minimum: 0, maximum: 1, step: 0.01, choices: [], odd: false };
const open: ParamInfo = { name: 'o', kind: 'float', default: 0, minimum: null, maximum: null, step: null, choices: [], odd: false };
const choice: ParamInfo = { name: 'm', kind: 'enum', default: 'a', minimum: null, maximum: null, step: null, choices: ['a', 'b'], odd: false };
const flag: ParamInfo = { name: 'f', kind: 'bool', default: false, minimum: null, maximum: null, step: null, choices: [], odd: false };

describe('checkNumber', () => {
  it.each([
    [odd, '', { ok: false, reason: 'required' }],
    [odd, '   ', { ok: false, reason: 'required' }],
    [odd, 'abc', { ok: false, reason: 'range' }],
    [odd, '5.5', { ok: false, reason: 'integer' }],
    [odd, '4', { ok: false, reason: 'odd' }],
    [odd, '33', { ok: false, reason: 'range' }],
    [odd, '1', { ok: false, reason: 'range' }],
    [odd, '7', { ok: true, value: 7 }],
    [real, '0.25', { ok: true, value: 0.25 }],
    [real, '1.5', { ok: false, reason: 'range' }],
    [open, '-1e6', { ok: true, value: -1_000_000 }],
    [open, 'Infinity', { ok: false, reason: 'range' }],
  ] as const)('%#: %j', (param, text, expected) => {
    expect(checkNumber(param, text)).toEqual(expected);
  });
});

describe('drafts', () => {
  it('[SET-03] starts from defaults, applies overrides and parses every kind', () => {
    const params = [odd, real, choice, flag];
    expect(defaultDrafts(params)).toEqual({ k: '5', s: '0.5', m: 'a', f: false });
    const drafts = defaultDrafts(params, { k: 9, m: 'b', f: true });
    expect(drafts).toEqual({ k: '9', s: '0.5', m: 'b', f: true });
    expect(parseDrafts(params, drafts)).toEqual({ values: { k: 9, s: 0.5, m: 'b', f: true }, errors: {} });
  });

  it('[SET-03] reports invalid numbers and repairs missing drafts', () => {
    expect(parseDrafts([odd, choice, flag], { k: '8' })).toEqual({ values: { m: 'a', f: false }, errors: { k: 'odd' } });
    expect(parseDrafts([odd], { k: true })).toEqual({ values: {}, errors: { k: 'required' } });
  });
});
