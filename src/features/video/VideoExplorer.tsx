import type { ReactNode } from 'react';
import { useContent } from '../../content/context';
import { formKey, useLab, type SourceChoice } from '../../lab/labContext';
import { NoResultYet, type Tab } from '../inspector/Inspector';
import { OperatorPanel } from '../inspector/OperatorPanel';
import { RunStatus } from '../inspector/RunStatus';
import { FrameExplorer } from './FrameExplorer';

function sourceIsVideo(source: SourceChoice | null, currentKind: string | undefined): boolean {
  if (!source) return currentKind === 'video';
  return (source.kind === 'sample' ? source.sample.kind : source.mediaKind) === 'video';
}

function Progress(): ReactNode {
  const { t } = useContent();
  const { run } = useLab();
  if (run.phase !== 'running' || !run.view || run.view.progress.total === 0) return null;
  const { done, total } = run.view.progress;
  return <progress value={done} max={total} aria-label={t('run.progress', { done, total })} style={{ width: '100%' }} />;
}

export function VideoExplorer({ onNavigate }: { onNavigate: (tab: Tab) => void }): ReactNode {
  const { t } = useContent();
  const { source, current, catalog, preset } = useLab();
  const isVideo = sourceIsVideo(source, current?.kind);

  if (!isVideo) {
    return (
      <section aria-labelledby="video-heading" className="stack">
        <h2 id="video-heading" tabIndex={-1}>
          {t('video.heading')}
        </h2>
        <p>{t('video.noVideo')}</p>
        <button type="button" className="primary" onClick={() => onNavigate('gallery')}>
          {t('inspector.goGallery')}
        </button>
      </section>
    );
  }
  return (
    <section aria-labelledby="video-heading" className="stack">
      <h2 id="video-heading" tabIndex={-1}>
        {t('video.heading')}
      </h2>
      <p>{t('video.intro')}</p>
      <div className="inspector-grid">
        {source && catalog.status === 'ready' ? (
          <OperatorPanel
            key={formKey(source, preset)}
            kind="video"
            operators={catalog.operators.filter((op) => op.kind === 'video')}
            suggestion={source.kind === 'sample' ? source.sample : null}
            maxRepeats={catalog.limits.timingRepeats}
          />
        ) : (
          <div className="card">
            <p>{t('inspector.noSourceForRun')}</p>
          </div>
        )}
        <div className="stack">
          <RunStatus />
          <Progress />
          {current?.kind === 'video' ? <FrameExplorer key={current.experimentId} current={current} /> : <NoResultYet />}
        </div>
      </div>
    </section>
  );
}
