import { useEffect, useId, useState, type ReactNode } from 'react';
import type { ExperimentView, FrameView } from '../../api/schemas';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';
import { Measurements } from '../inspector/Measurements';
import { TimingPanel } from '../inspector/TimingPanel';
import { usePlayback } from './usePlayback';

function useFrames(experimentId: string): FrameView[] | null {
  const { api } = useLab();
  const [loaded, setLoaded] = useState<{ id: string; frames: FrameView[] } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.frames(experimentId, controller.signal).then(
      (frames) => setLoaded({ id: experimentId, frames }),
      () => undefined, // a missing list only disables the per-frame readout
    );
    return () => controller.abort();
  }, [api, experimentId]);
  return loaded?.id === experimentId ? loaded.frames : null;
}

const milliseconds = (seconds: number): number => Math.round(seconds * 1000) / 1000;

function FrameReadout({ frame, total }: { frame: FrameView | undefined; total: number }): ReactNode {
  const { t, formatNumber } = useContent();
  if (!frame) return null;
  const centroid = frame.measurements['centroid'];
  const found = Array.isArray(centroid) && centroid.length === 2;
  return (
    <div className="card stack" aria-live="polite">
      <p>{t('video.frame', { position: frame.position + 1, total })}</p>
      <p className="mono">{t('video.time', { seconds: formatNumber(milliseconds(frame.timeSeconds)), index: frame.index })}</p>
      {'centroid' in frame.measurements ? (
        <p>
          {found
            ? t('video.centroid', { x: formatNumber(Number(centroid[0])), y: formatNumber(Number(centroid[1])) })
            : t('video.noDetection')}
        </p>
      ) : null}
    </div>
  );
}

function FrameTable({ frames }: { frames: FrameView[] }): ReactNode {
  const { t, formatNumber } = useContent();
  const hasMotion = frames.some((f) => 'centroid' in f.measurements);
  const cell = (value: unknown): string => (typeof value === 'number' ? formatNumber(value) : t('timing.notAvailable'));
  return (
    <details>
      <summary>{t('video.tableToggle')}</summary>
      <div className="scroll-x">
        <table>
          <caption>{t('video.tableCaption', { count: frames.length })}</caption>
          <thead>
            <tr>
              <th scope="col">{t('video.col.position')}</th>
              <th scope="col">{t('video.col.index')}</th>
              <th scope="col">{t('video.col.time')}</th>
              {hasMotion ? <th scope="col">{t('video.col.x')}</th> : null}
              {hasMotion ? <th scope="col">{t('video.col.y')}</th> : null}
            </tr>
          </thead>
          <tbody>
            {frames.map((frame) => {
              const centroid = frame.measurements['centroid'];
              const point = Array.isArray(centroid) ? centroid : [];
              return (
                <tr key={frame.position}>
                  <th scope="row">{frame.position + 1}</th>
                  <td className="num">{frame.index}</td>
                  <td className="num">{formatNumber(milliseconds(frame.timeSeconds))}</td>
                  {hasMotion ? <td className="num">{cell(point[0])}</td> : null}
                  {hasMotion ? <td className="num">{cell(point[1])}</td> : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** Browse the sampled frames of a finished video experiment: scrub, step or play, and read per-frame numbers. */
export function FrameExplorer({ current }: { current: ExperimentView }): ReactNode {
  const { t } = useContent();
  const { api } = useLab();
  const sliderId = useId();
  const frames = useFrames(current.experimentId);
  const total = current.frameCount;
  const { position, playing, seek, toggle, last } = usePlayback(total);
  const frame = frames?.[position];
  const alt = (layer: 'source' | 'output'): string => t(`video.alt.${layer}`, { position: position + 1, total });

  return (
    <>
      <div className="panes">
        {(['source', 'output'] as const).map((layer) => (
          <figure key={layer} style={{ margin: 0 }}>
            <figcaption>
              <h4>{t(`video.layer.${layer}`)}</h4>
            </figcaption>
            <div className="pane-frame">
              <img src={api.pictureUrl(current.experimentId, layer, position)} alt={alt(layer)} style={{ width: '100%', imageRendering: 'pixelated' }} />
            </div>
          </figure>
        ))}
      </div>
      <div className="card stack">
        <div className="row">
          <button type="button" onClick={() => seek(position - 1)} disabled={position === 0}>
            {t('video.prev')}
          </button>
          <button type="button" className="primary" onClick={toggle} aria-pressed={playing}>
            {playing ? t('video.pause') : t('video.play')}
          </button>
          <button type="button" onClick={() => seek(position + 1)} disabled={position >= last}>
            {t('video.next')}
          </button>
        </div>
        <div className="param">
          <label htmlFor={sliderId}>{t('video.timeline')}</label>
          <input
            id={sliderId}
            type="range"
            min={0}
            max={last}
            step={1}
            value={position}
            aria-valuetext={t('video.frame', { position: position + 1, total })}
            onChange={(event) => seek(Number(event.target.value))}
          />
        </div>
      </div>
      <FrameReadout frame={frame} total={total} />
      {frames ? <FrameTable frames={frames} /> : null}
      {current.result ? <Measurements measurements={current.result.measurements} /> : null}
      {current.result ? <TimingPanel timing={current.result.timing} /> : null}
    </>
  );
}
