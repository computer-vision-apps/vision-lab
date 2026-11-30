import type { ReactNode } from 'react';
import type { SampleInfo } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { useLab } from '../../lab/labContext';
import { SampleCard } from './SampleCard';
import { UploadPanel } from './UploadPanel';

interface Props {
  readonly onChosen: (kind: 'image' | 'video') => void;
}

const ORIGINS = ['real', 'synthetic'] as const;
const GROUP_TEXT = {
  real: { heading: 'gallery.origin.real.heading', intro: 'gallery.origin.real.intro' },
  synthetic: { heading: 'gallery.origin.synthetic.heading', intro: 'gallery.origin.synthetic.intro' },
} as const;

function SampleGroup({ origin, samples, onChosen }: { origin: SampleInfo['origin']; samples: readonly SampleInfo[] } & Props): ReactNode {
  const { t } = useContent();
  if (samples.length === 0) return null;
  return (
    <section aria-labelledby={`samples-${origin}`} className="stack">
      <div>
        <h3 id={`samples-${origin}`}>{t(GROUP_TEXT[origin].heading)}</h3>
        <p className="muted">{t(GROUP_TEXT[origin].intro)}</p>
      </div>
      <ul className="sample-grid">
        {samples.map((sample) => (
          <SampleCard key={sample.id} sample={sample} onChosen={onChosen} />
        ))}
      </ul>
    </section>
  );
}

export function Gallery({ onChosen }: Props): ReactNode {
  const { t, has } = useContent();
  const { catalog, reloadCatalog } = useLab();
  const demo = catalog.status === 'ready' && catalog.limits.mode === 'demo';

  return (
    <section aria-labelledby="gallery-heading" className="stack">
      <div>
        <h2 id="gallery-heading" tabIndex={-1}>
          {t('gallery.heading')}
        </h2>
        <p>{demo ? t('gallery.introDemo') : t('gallery.intro')}</p>
      </div>
      {catalog.status === 'loading' ? <StatusMessage kind="info">{t('gallery.loading')}</StatusMessage> : null}
      {catalog.status === 'error' ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: reloadCatalog }}>
          {t('gallery.loadFailed')} {describeError(catalog.error, t, has)}
        </StatusMessage>
      ) : null}
      {catalog.status === 'ready' ? (
        <>
          {catalog.samples.length === 0 ? <p>{t('gallery.empty')}</p> : null}
          {ORIGINS.map((origin) => (
            <SampleGroup
              key={origin}
              origin={origin}
              samples={catalog.samples.filter((sample) => sample.origin === origin)}
              onChosen={onChosen}
            />
          ))}
          <UploadPanel limits={catalog.limits} onChosen={onChosen} />
        </>
      ) : null}
    </section>
  );
}
