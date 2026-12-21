import type { ReactNode } from 'react';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';
import { InspectorResults } from './InspectorResults';
import { RunStatus } from './RunStatus';
import { SourceControls } from './SourceControls';

export type Tab = 'gallery' | 'inspector' | 'video' | 'results' | 'harness' | 'help';

/** Shown where a result would be: "waiting" only while something is running, otherwise the next step. */
export function NoResultYet(): ReactNode {
  const { t } = useContent();
  const { run } = useLab();
  return <p className="muted">{t(run.phase === 'running' ? 'inspector.waiting' : 'inspector.noResult')}</p>;
}

interface Props {
  readonly onNavigate: (tab: Tab) => void;
}

interface NoticeProps extends Props {
  readonly message: string;
  readonly action: string;
  readonly target: Tab;
}

function Notice({ message, action, target, onNavigate }: NoticeProps): ReactNode {
  const { t } = useContent();
  return (
    <section aria-labelledby="inspector-heading" className="stack">
      <h2 id="inspector-heading" tabIndex={-1}>
        {t('inspector.heading')}
      </h2>
      <p>{message}</p>
      <button type="button" className="primary" onClick={() => onNavigate(target)}>
        {action}
      </button>
    </section>
  );
}

export function Inspector({ onNavigate }: Props): ReactNode {
  const { t } = useContent();
  const { source, current } = useLab();
  const kind = source ? (source.kind === 'sample' ? source.sample.kind : source.mediaKind) : current?.kind;

  if (!kind) {
    return <Notice message={t('inspector.noSource')} action={t('inspector.goGallery')} target="gallery" onNavigate={onNavigate} />;
  }
  if (kind === 'video') {
    return <Notice message={t('inspector.videoHint')} action={t('inspector.goVideo')} target="video" onNavigate={onNavigate} />;
  }
  return (
    <section aria-labelledby="inspector-heading" className="stack">
      <h2 id="inspector-heading" tabIndex={-1}>
        {t('inspector.heading')}
      </h2>
      <div className="inspector-grid">
        <SourceControls kind="image" onGallery={() => onNavigate('gallery')} />
        <div className="stack">
          <RunStatus />
          {current ? <InspectorResults key={current.experimentId} current={current} /> : <NoResultYet />}
        </div>
      </div>
    </section>
  );
}
