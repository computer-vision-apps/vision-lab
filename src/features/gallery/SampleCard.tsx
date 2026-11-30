import type { ReactNode } from 'react';
import type { SampleInfo } from '../../api/schemas';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';

interface Props {
  readonly sample: SampleInfo;
  readonly onChosen: (kind: 'image' | 'video') => void;
}

export function SampleCard({ sample, onChosen }: Props): ReactNode {
  const { t, has } = useContent();
  const { api, chooseSource } = useLab();
  const word = (suffix: string): string => (has(`samples.${sample.id}.${suffix}`) ? t(`samples.${sample.id}.${suffix}`) : '');
  const title = word('title') || sample.id;
  const size =
    sample.kind === 'video' && sample.frames !== null && sample.fps !== null
      ? t('gallery.sample.videoSize', { width: sample.width, height: sample.height, frames: sample.frames, fps: sample.fps })
      : t('gallery.sample.imageSize', { width: sample.width, height: sample.height });

  return (
    <li className="card sample-card">
      <img src={api.samplePreviewUrl(sample.id)} alt={t('gallery.sample.previewAlt', { title })} loading="lazy" />
      <h3>{title}</h3>
      <p>{word('description')}</p>
      <p className="muted">
        {t(`gallery.sample.kind.${sample.kind}`)} · <span className="mono">{size}</span>
      </p>
      <details>
        <summary>{t('gallery.sample.provenance')}</summary>
        <dl className="kv">
          {sample.author ? (
            <>
              <dt>{t('gallery.sample.authorLabel')}</dt>
              <dd>{sample.author}</dd>
            </>
          ) : null}
          <dt>{t('gallery.sample.licenseLabel')}</dt>
          <dd>{sample.licenseUrl ? <a href={sample.licenseUrl} rel="noreferrer noopener" target="_blank">{sample.license}</a> : sample.license}</dd>
          <dt>{t('gallery.sample.sourceLabel')}</dt>
          <dd className="mono">
            {sample.origin === 'real' ? (
              <a href={sample.source} rel="noreferrer noopener" target="_blank">
                {t('gallery.sample.sourceLink')}
              </a>
            ) : (
              sample.source
            )}
          </dd>
          <dt>{t('gallery.sample.checksumLabel')}</dt>
          <dd className="mono">{sample.sha256}</dd>
          <dt>{t('gallery.sample.bytesLabel')}</dt>
          <dd className="num">{t('gallery.sample.bytes', { bytes: sample.bytes })}</dd>
        </dl>
        {sample.attribution ? <p className="muted">{sample.attribution}</p> : null}
      </details>
      <div className="actions">
        <button
          type="button"
          className="primary"
          onClick={() => {
            chooseSource({ kind: 'sample', sample });
            onChosen(sample.kind);
          }}
        >
          {t('gallery.sample.use', { title })}
        </button>
      </div>
    </li>
  );
}
