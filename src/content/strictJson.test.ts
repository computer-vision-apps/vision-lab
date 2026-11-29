import { describe, expect, it } from 'vitest';
import { parseStrictJson, StrictJsonError } from './strictJson';

const rejects = (text: string, pattern: RegExp): void => {
  expect(() => parseStrictJson(text)).toThrow(StrictJsonError);
  expect(() => parseStrictJson(text)).toThrow(pattern);
};

describe('parseStrictJson', () => {
  it('parses what JSON.parse parses', () => {
    const text = JSON.stringify({ a: [1, -2.5e3, 0, true, false, null, 'x'], b: { c: 'é\n\t"\\/' }, d: [], e: {} });
    expect(parseStrictJson(text)).toEqual(JSON.parse(text));
    expect(parseStrictJson(' \n\t[ 1 , 2 ] \r\n')).toEqual([1, 2]);
    expect(parseStrictJson('"\\u00e9\\u4e2d\\b\\f\\r"')).toBe('é中\b\f\r');
    expect(parseStrictJson('0')).toBe(0);
    expect(parseStrictJson('-0.5E+2')).toBe(-50);
  });

  it('ignores a byte-order mark', () => {
    expect(parseStrictJson('﻿{"a":1}')).toEqual({ a: 1 });
  });

  it('[LANG-06] rejects duplicate keys, at any depth, which JSON.parse would silently accept', () => {
    rejects('{"a":1,"a":2}', /duplicate key "a"/);
    rejects('{"x":{"k":1,"k":2}}', /duplicate key "k"/);
    expect(JSON.parse('{"a":1,"a":2}')).toEqual({ a: 2 });
  });

  it('[LANG-06] refuses __proto__ so content can never pollute prototypes', () => {
    rejects('{"__proto__":{"x":1}}', /__proto__/);
  });

  it.each([
    ['{"a":1,}', /expected/],
    ['[1,]', /bad number|unexpected/],
    ['{"a":}', /bad number/],
    ['{a:1}', /expected/],
    ["{'a':1}", /expected/],
    ['[1 2]', /expected "," or "]"/],
    ['{"a":1 "b":2}', /expected "," or "}"/],
    ['{"a" 1}', /expected ":"/],
    ['"abc', /unterminated/],
    ['"a\\x"', /bad escape/],
    ['"\\u12G4"', /bad unicode/],
    ['"a\nb"', /control character/],
    ['tru', /unexpected token/],
    ['nul', /unexpected token/],
    ['01', /trailing/],
    ['1 2', /trailing/],
    ['', /bad number/],
    ['{"a":1}}', /trailing/],
    ['-', /bad number/],
  ])('rejects malformed input %j', (text, pattern) => {
    rejects(text, pattern);
  });

  it('[LANG-06] limits nesting depth and document size', () => {
    rejects('['.repeat(40) + ']'.repeat(40), /nesting too deep/);
    expect(parseStrictJson('['.repeat(30) + ']'.repeat(30))).toBeTruthy();
    rejects(`"${'x'.repeat(2_000_001)}"`, /too large/);
  });

  it('reports the position of the problem', () => {
    rejects('{"a":1, "b" 2}', /at character \d+/);
  });
});
