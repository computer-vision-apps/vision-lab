import type { ReactNode } from 'react';
import type { SampleInfo } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { useLab } from '../../lab/labContext';
import { SampleCard } from './SampleCard';
import { UPLOAD_INPUT_ID, UploadPanel } from './UploadPanel';

interface Props {
  readonly onChosen: (kind: 'image' | 'video') => void;
}

const ORIGINS = ['synthetic', 'real'] as const;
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

function GalleryActions({ shapes, onChosen, canUpload }: Props & {
  readonly shapes: SampleInfo | undefined;
  readonly canUpload: boolean;
}): ReactNode {
  const { t } = useContent();
  const { chooseSource } = useLab();
  return (
    <div className="row">
      {shapes ? (
        <button type="button" className="primary" onClick={() => {
          chooseSource({ kind: 'sample', sample: shapes });
          onChosen(shapes.kind);
        }}>
          {t('gallery.start')}
        </button>
      ) : null}
      {canUpload ? (
        <a href={`#${UPLOAD_INPUT_ID}`} onClick={(event) => {
          event.preventDefault();
          document.getElementById(UPLOAD_INPUT_ID)?.focus();
        }}>
          {t('gallery.upload.jump')}
        </a>
      ) : null}
    </div>
  );
}

function GallerySamples({ onChosen }: Props): ReactNode {
  const { t, has } = useContent();
  const { samples: { state, reload } } = useLab();
  if (state.status === 'loading') return <StatusMessage kind="info">{t('gallery.loading')}</StatusMessage>;
  if (state.status === 'error') {
    return (
      <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: reload }}>
        {t('gallery.loadFailed')} {describeError(state.error, t, has)}
      </StatusMessage>
    );
  }
  if (state.data.length === 0) return <p>{t('gallery.empty')}</p>;
  return ORIGINS.map((origin) => (
    <SampleGroup key={origin} origin={origin} samples={state.data.filter((sample) => sample.origin === origin)}
      onChosen={onChosen} />
  ));
}

const INTRO = { local: 'gallery.intro', demo: 'gallery.introDemo', unknown: 'gallery.introUnknown' } as const;

export function Gallery({ onChosen }: Props): ReactNode {
  const { t } = useContent();
  const { samples: { state }, limits } = useLab();
  const shapes = state.status === 'ready' ? state.data.find((sample) => sample.id === 'shapes') : undefined;

  return (
    <section aria-labelledby="gallery-heading" className="stack">
      <div>
        <h2 id="gallery-heading" tabIndex={-1}>
          {t('gallery.heading')}
        </h2>
        {shapes || limits ? (
          <GalleryActions shapes={shapes} onChosen={onChosen} canUpload={limits !== undefined} />
        ) : null}
        <p>{t(INTRO[limits?.mode ?? 'unknown'])}</p>
      </div>
      {limits ? <UploadPanel key={JSON.stringify(limits)} limits={limits} onChosen={onChosen} /> : null}
      <GallerySamples onChosen={onChosen} />
    </section>
  );
}
