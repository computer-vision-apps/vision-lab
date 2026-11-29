import type { ReactNode } from 'react';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { useLab } from '../../lab/labContext';
import { SampleCard } from './SampleCard';
import { UploadPanel } from './UploadPanel';

interface Props {
  readonly onChosen: (kind: 'image' | 'video') => void;
}

export function Gallery({ onChosen }: Props): ReactNode {
  const { t, has } = useContent();
  const { catalog, reloadCatalog } = useLab();

  return (
    <section aria-labelledby="gallery-heading" className="stack">
      <div>
        <h2 id="gallery-heading" tabIndex={-1}>
          {t('gallery.heading')}
        </h2>
        <p>{t('gallery.intro')}</p>
      </div>
      {catalog.status === 'loading' ? <StatusMessage kind="info">{t('gallery.loading')}</StatusMessage> : null}
      {catalog.status === 'error' ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: reloadCatalog }}>
          {t('gallery.loadFailed')} {describeError(catalog.error, t, has)}
        </StatusMessage>
      ) : null}
      {catalog.status === 'ready' ? (
        <>
          <h3>{t('gallery.samples.heading')}</h3>
          {catalog.samples.length === 0 ? <p>{t('gallery.empty')}</p> : null}
          <ul className="sample-grid">
            {catalog.samples.map((sample) => (
              <SampleCard key={sample.id} sample={sample} onChosen={onChosen} />
            ))}
          </ul>
          <UploadPanel limits={catalog.limits} onChosen={onChosen} />
        </>
      ) : null}
    </section>
  );
}
