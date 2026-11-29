import { describe, expect, it } from 'vitest';
import { argumentNames } from './validate';
import { ContentError, validateContent } from './validate';
import { parse } from '@formatjs/icu-messageformat-parser';

interface Block {
  name: string;
  dir: string;
  messages: Record<string, unknown>;
}
interface Doc {
  schemaVersion: unknown;
  app: unknown;
  defaultLocale: unknown;
  locales: Record<string, Block>;
  [extra: string]: unknown;
}

const base = (): Doc => ({
  schemaVersion: 1,
  app: 'vision-lab',
  defaultLocale: 'en',
  locales: {
    en: {
      name: 'English',
      dir: 'ltr',
      messages: { 'a.b': 'Hello {name}', 'c.d': '{n, plural, one {# frame} other {# frames}}' },
    },
    es: {
      name: 'Español',
      dir: 'ltr',
      messages: { 'a.b': 'Hola {name}', 'c.d': '{n, plural, one {# fotograma} other {# fotogramas}}' },
    },
  },
});

/** One language block of a test document (throws, rather than asserting non-null, if the test names a bad one). */
function block(doc: Doc, code: string): Block {
  const found = doc.locales[code];
  if (!found) throw new Error(`no locale ${code} in the test document`);
  return found;
}

function problems(mutate: (doc: Doc) => void): string {
  const doc = base();
  mutate(doc);
  try {
    validateContent(doc);
  } catch (error) {
    expect(error).toBeInstanceOf(ContentError);
    return (error as ContentError).problems.join(' | ');
  }
  return '';
}

describe('validateContent', () => {
  it('accepts a well-formed two-language document', () => {
    const model = validateContent(base());
    expect(Object.keys(model.locales)).toEqual(['en', 'es']);
  });

  it('collects the argument names of nested plural and select messages', () => {
    const names = argumentNames(parse('{a} {n, plural, one {{b} #} other {{c}}} {g, select, x {{d}} other {e}}'));
    expect([...names].sort()).toEqual(['a', 'b', 'c', 'd', 'g', 'n']);
  });

  it('rejects structural problems', () => {
    expect(problems((d) => (d['schemaVersion'] = 2))).toMatch(/schemaVersion/);
    expect(problems((d) => (d['app'] = 'other'))).toMatch(/app/);
    expect(problems((d) => (d['extra'] = true))).toMatch(/unrecognized|extra/i);
    expect(problems((d) => (block(d, 'en').dir = 'up'))).toMatch(/dir/);
    expect(problems((d) => (block(d, 'en').messages['a.b'] = 5))).toMatch(/messages/);
    expect(() => validateContent(null)).toThrow(ContentError);
    expect(() => validateContent('text')).toThrow(ContentError);
  });

  it('requires the default locale to exist and every message to be non-empty', () => {
    expect(problems((d) => (d['defaultLocale'] = 'fr'))).toMatch(/default locale fr is not defined/);
    expect(problems((d) => (block(d, 'en').messages['a.b'] = '   '))).toMatch(/empty message/);
  });

  it('[LANG-02] detects missing and extra keys between locales', () => {
    expect(problems((d) => delete block(d, 'es').messages['c.d'])).toMatch(/es: missing key c\.d/);
    expect(problems((d) => (block(d, 'es').messages['x.y'] = 'extra'))).toMatch(/es: extra key x\.y/);
  });

  it('[LANG-02] detects placeholder drift, including inside plurals', () => {
    expect(problems((d) => (block(d, 'es').messages['a.b'] = 'Hola {nombre}'))).toMatch(/placeholders differ/);
    expect(problems((d) => (block(d, 'es').messages['a.b'] = 'Hola'))).toMatch(/placeholders differ/);
    expect(problems((d) => (block(d, 'es').messages['c.d'] = '{count, plural, one {#} other {#}}'))).toMatch(/placeholders differ/);
  });

  it('[LANG-02] rejects markup and invalid message syntax in any language', () => {
    expect(problems((d) => (block(d, 'en').messages['a.b'] = '<b>Hi</b> {name}'))).toMatch(/markup is not allowed/);
    expect(problems((d) => (block(d, 'es').messages['a.b'] = 'Hola {name'))).toMatch(/not valid message syntax/);
    expect(problems((d) => (block(d, 'en').messages['a.b'] = 'Hi {n, plural, one {x}}'))).toMatch(/not valid message syntax/);
  });
});
