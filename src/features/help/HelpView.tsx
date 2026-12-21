import type { ReactNode } from 'react';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';

const MIB = 1024 * 1024;
const KEY_ITEMS = ['arrows', 'shift', 'tab', 'numbers'] as const;

export function HelpView(): ReactNode {
  const { t } = useContent();
  const { limits, server } = useLab();
  const limitsText =
    limits
      ? t('help.limits.body', {
          imageMb: Math.round(limits.imageBytes / MIB),
          videoMb: Math.round(limits.videoBytes / MIB),
          side: limits.imageSide,
          seconds: limits.videoSeconds,
          frames: limits.storedFrames,
          experiments: limits.experimentsPerSession,
        })
      : t(server.state.status === 'loading' ? 'common.loading' : 'help.limits.unavailable');
  const mode = limits?.mode ?? 'unknown';
  return (
    <section aria-labelledby="help-heading" className="stack">
      <h2 id="help-heading" tabIndex={-1}>{t('help.heading')}</h2>
      <section className="card" aria-labelledby="help-mode">
        <h3 id="help-mode">{t(`help.${mode}.title`)}</h3>
        <p>{t(`help.${mode}.body`)}</p>
      </section>
      {limits ? (
        <section className="card" aria-labelledby="help-data">
          <h3 id="help-data">{t('help.data.title')}</h3>
          <p>{t('help.data.body')}</p>
        </section>
      ) : null}
      <section className="card" aria-labelledby="help-limits">
        <h3 id="help-limits">{t('help.limits.title')}</h3>
        <p>{limitsText}</p>
      </section>
      <section className="card" aria-labelledby="help-keys">
        <h3 id="help-keys">{t('help.keyboard.title')}</h3>
        <ul>{KEY_ITEMS.map((item) => <li key={item}>{t(`help.keyboard.${item}`)}</li>)}</ul>
      </section>
      {(['accessibility', 'limitations', 'licenses'] as const).map((part) => (
        <section key={part} className="card" aria-labelledby={`help-${part}`}>
          <h3 id={`help-${part}`}>{t(`help.${part}.title`)}</h3>
          <p>{t(`help.${part}.body`)}</p>
        </section>
      ))}
    </section>
  );
}
