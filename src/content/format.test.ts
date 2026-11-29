import { describe, expect, it, vi } from 'vitest';
import { createTranslator, resolveLocale } from './format';
import { validateContent } from './validate';

const model = validateContent({
  schemaVersion: 1,
  app: 'vision-lab',
  defaultLocale: 'en',
  locales: {
    en: {
      name: 'English',
      dir: 'ltr',
      messages: {
        greet: 'Hello {name}',
        frames: '{count, plural, one {# frame} other {# frames}}',
        count: '{n, number} bytes',
        onlyEn: 'Only English {x}',
      },
    },
    es: {
      name: 'Español',
      dir: 'ltr',
      messages: {
        greet: 'Hola {name}',
        frames: '{count, plural, one {# fotograma} other {# fotogramas}}',
        count: '{n, number} bytes',
        onlyEn: 'Solo español {x}',
      },
    },
    'pt-BR': { name: 'Português', dir: 'ltr', messages: { greet: 'Olá {name}', frames: '{count} q', count: '{n} b', onlyEn: '{x}' } },
  },
});

describe('createTranslator', () => {
  it('formats named values and plurals per locale', () => {
    const en = createTranslator(model, 'en');
    expect(en.t('greet', { name: 'Ana' })).toBe('Hello Ana');
    expect(en.t('frames', { count: 1 })).toBe('1 frame');
    expect(en.t('frames', { count: 3 })).toBe('3 frames');
    const es = createTranslator(model, 'es');
    expect(es.t('frames', { count: 1 })).toBe('1 fotograma');
    expect(es.t('frames', { count: 3 })).toBe('3 fotogramas');
    expect(es.t('greet', { name: 'Ana' })).toBe('Hola Ana');
  });

  it('formats numbers using the active locale', () => {
    expect(createTranslator(model, 'en').t('count', { n: 1234567.5 })).toBe('1,234,567.5 bytes');
    expect(createTranslator(model, 'es').t('count', { n: 1234567.5 })).toBe('1.234.567,5 bytes');
  });

  it('[LANG-05] falls back to the default locale for unknown locales and reports truly missing keys without showing them', () => {
    const missing = vi.fn();
    const { t, has } = createTranslator(model, 'xx', missing);
    expect(t('greet', { name: 'Ana' })).toBe('Hello Ana');
    expect(t('does.not.exist')).toBe('');
    expect(missing).toHaveBeenCalledWith('does.not.exist');
    expect(has('greet')).toBe(true);
    expect(has('does.not.exist')).toBe(false);
  });

  it('[LANG-05] never leaks a key or throws when a required value is missing', () => {
    const missing = vi.fn();
    const { t } = createTranslator(model, 'en', missing);
    expect(t('greet')).toBe('');
    expect(missing).toHaveBeenCalledWith('greet');
  });

  it('caches compiled messages', () => {
    const { t } = createTranslator(model, 'en');
    expect(t('greet', { name: 'A' })).toBe('Hello A');
    expect(t('greet', { name: 'B' })).toBe('Hello B');
  });
});

describe('resolveLocale', () => {
  it('[LANG-01] prefers the saved choice, then the device languages, then the default', () => {
    expect(resolveLocale(model, 'es', ['en-US'])).toBe('es');
    expect(resolveLocale(model, 'zz', ['es-MX', 'en'])).toBe('es');
    expect(resolveLocale(model, null, ['fr-FR', 'pt-BR'])).toBe('pt-BR');
    expect(resolveLocale(model, null, ['pt-PT'])).toBe('pt-BR');
    expect(resolveLocale(model, null, ['PT-br'])).toBe('pt-BR');
    expect(resolveLocale(model, null, ['fr'])).toBe('en');
    expect(resolveLocale(model, null, [])).toBe('en');
  });
});
