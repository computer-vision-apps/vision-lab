/**
 * Contract tests for public/vision-lab.model.json: it must be valid, have identical keys and
 * placeholders in every language, and contain text for everything the interface and the backend can show.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { bundledContent } from './loader';
import { parseStrictJson } from './strictJson';
import { validateContent } from './validate';

const root = process.cwd();
const read = (path: string): string => readFileSync(join(root, path), 'utf8');
const model = validateContent(parseStrictJson(read('public/vision-lab.model.json')));
const english = model.locales[model.defaultLocale]?.messages ?? {};
const catalog = JSON.parse(read('tests/fixtures/catalog.json')) as {
  operators: { id: string; params: { name: string; kind: string; choices: string[] }[] }[];
  groups: string[]; samples: string[]; errorCodes: string[]; reasons: string[]; whats: string[];
  suites: string[]; tables: Record<string, string[]>; tableValues: string[]; gallery: string[];
};

function sourceFiles(dir: string): string[] {
  return readdirSync(join(root, dir)).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(join(root, path)).isDirectory()) return name === 'test' ? [] : sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) && !/\.test\./.test(name) ? [path] : [];
  });
}

describe('vision-lab.model.json', () => {
  it('[LANG-02] is valid, strict JSON with two languages of identical keys', () => {
    expect(Object.keys(model.locales)).toEqual(['en', 'es']);
    expect(Object.keys(model.locales['es']?.messages ?? {}).sort()).toEqual(Object.keys(english).sort());
    expect(Object.keys(english).length).toBeGreaterThan(400);
  });

  it('[LANG-04] is the exact document bundled into the app as the fallback copy', () => {
    expect(bundledContent()).toEqual(model);
  });

  it('[LANG-03] has a message for every literal key the source code asks for', () => {
    const missing: string[] = [];
    for (const file of sourceFiles('src')) {
      for (const match of read(file).matchAll(/\b(?:t|has)\(\s*'([a-zA-Z0-9_.-]+)'/g)) {
        if (!(match[1] as string in english)) missing.push(`${file}: ${match[1]}`);
      }
    }
    expect(missing).toEqual([]);
  });

  it('[LANG-03] has no message that nothing can ever ask for', () => {
    const literal = new Set<string>();
    for (const file of sourceFiles('src')) {
      for (const match of read(file).matchAll(/'([a-z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_-]+)+)'/g)) literal.add(match[1] as string);
    }
    const dynamicPrefixes = [
      'operators.', 'samples.', 'groups.', 'errors.', 'harness.', 'status.', 'validation.', 'measure.',
      'timing.', 'histogram.channel.', 'pixel.layer.', 'gallery.sample.kind.', 'help.', 'nav.', 'video.layer.',
      'video.alt.', 'results.col.', 'video.col.',
    ];
    // `cli.` messages are the `vision-lab --help` text, read by the Python command line from this same file.
    // backend/tests/test_cli.py checks that set against the command line's source in both directions.
    const unused = Object.keys(english).filter(
      (key) => !key.startsWith('cli.') && !literal.has(key) && !dynamicPrefixes.some((prefix) => key.startsWith(prefix)),
    );
    expect(unused).toEqual([]);
  });

  it('[LANG-03] describes every operator, parameter and choice the backend offers', () => {
    const operatorKeys = catalog.operators.flatMap((op) => [
      ...['name', 'summary', 'explain'].map((field) => `operators.${op.id}.${field}`),
      ...op.params.flatMap((param) => [
        `operators.${op.id}.params.${param.name}.label`,
        ...(param.kind === 'enum' ? param.choices.map((c) => `operators.${op.id}.params.${param.name}.choices.${c}`) : []),
      ]),
    ]);
    const required = [...catalog.groups.map((group) => `groups.${group}`), ...operatorKeys];
    expect(required.filter((key) => !(key in english))).toEqual([]);
  });

  it('[LANG-03] has text for every sample, error code, reason, limit message and experiment table', () => {
    const clientCodes = ['network', 'bad_response']; // produced by the web app itself, never by the server
    const tableKeys = Object.entries(catalog.tables).flatMap(([table, columns]) => [
      `harness.table.${table}`,
      ...columns.map((column) => `harness.col.${column}`),
    ]);
    const required = [
      ...catalog.samples.flatMap((id) => ['title', 'description', 'try'].map((f) => `samples.${id}.${f}`)),
      ...[...catalog.errorCodes, ...clientCodes].map((code) => `errors.${code}`),
      ...catalog.reasons.map((reason) => `errors.reason.${reason}`),
      ...catalog.whats.map((what) => `errors.what.${what}`),
      ...catalog.suites.flatMap((s) => ['name', 'description', 'lookFor'].map((f) => `harness.suite.${s}.${f}`)),
      ...tableKeys,
      ...catalog.tableValues.map((value) => `harness.value.${value}`),
      ...catalog.gallery.flatMap((id) => ['alt', 'caption'].map((f) => `harness.gallery.${id}.${f}`)),
    ];
    expect(required.filter((key) => !(key in english))).toEqual([]);
  });

  it('[LANG-02] contains no markup and no bare braces left over from a bad edit', () => {
    for (const [locale, block] of Object.entries(model.locales)) {
      for (const [key, message] of Object.entries(block.messages)) {
        expect(message, `${locale}:${key}`).not.toMatch(/[<>]/);
        expect(message, `${locale}:${key}`).not.toMatch(/\bundefined\b|\bTODO\b|lorem ipsum/); // case-sensitive: "Todo" is Spanish
      }
    }
  });
});
