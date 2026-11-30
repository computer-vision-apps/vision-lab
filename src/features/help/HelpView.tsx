import type { ReactNode } from 'react';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';

const MIB = 1024 * 1024;
const KEY_ITEMS = ['arrows', 'shift', 'tab', 'numbers'] as const;

export function HelpView(): ReactNode {
  const { t } = useContent();
  const { catalog } = useLab();
  const limits =
    catalog.status === 'ready'
      ? t('help.limits.body', {
          imageMb: Math.round(catalog.limits.imageBytes / MIB),
          videoMb: Math.round(catalog.limits.videoBytes / MIB),
          side: catalog.limits.imageSide,
          seconds: catalog.limits.videoSeconds,
          frames: catalog.limits.storedFrames,
          experiments: catalog.limits.experimentsPerSession,
        })
      : t('help.limits.unavailable');
  return (
    <section aria-labelledby="help-heading" className="stack">
      <h2 id="help-heading" tabIndex={-1}>{t('help.heading')}</h2>
      {([catalog.status === 'ready' && catalog.limits.mode === 'demo' ? 'demo' : 'local', 'data'] as const).map((part) => (
        <section key={part} className="card" aria-labelledby={`help-${part}`}>
          <h3 id={`help-${part}`}>{t(`help.${part}.title`)}</h3>
          <p>{t(`help.${part}.body`)}</p>
        </section>
      ))}
      <section className="card" aria-labelledby="help-limits">
        <h3 id="help-limits">{t('help.limits.title')}</h3>
        <p>{limits}</p>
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
