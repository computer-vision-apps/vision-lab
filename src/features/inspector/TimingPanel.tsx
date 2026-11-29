import type { ReactNode } from 'react';
import { useContent } from '../../content/context';

type Bag = Record<string, unknown>;

const IMAGE_ROWS: [string, string, string][] = [
  ['repeats', 'timing.repeats', ''],
  ['warmupMs', 'timing.warmupMs', 'ms'],
  ['medianMs', 'timing.medianMs', 'ms'],
  ['minMs', 'timing.minMs', 'ms'],
  ['maxMs', 'timing.maxMs', 'ms'],
  ['meanMs', 'timing.meanMs', 'ms'],
];
const VIDEO_ROWS: [string, string, string][] = [
  ['processedFrames', 'timing.processedFrames', ''],
  ['sampledEvery', 'timing.sampledEvery', ''],
  ['sourceFps', 'timing.sourceFps', 'fps'],
  ['processedFps', 'timing.processedFps', 'fps'],
  ['endToEndFps', 'timing.endToEndFps', 'fps'],
  ['videoSecondsPerWallSecond', 'timing.videoSecondsPerWallSecond', ''],
  ['wallSeconds', 'timing.wallSeconds', 's'],
  ['medianMs', 'timing.frameMedianMs', 'ms'],
  ['p95Ms', 'timing.frameP95Ms', 'ms'],
  ['maxMs', 'timing.frameMaxMs', 'ms'],
];
const SHARED_ROWS: [string, string, string][] = [
  ['cpuSeconds', 'timing.cpuSeconds', 's'],
  ['rssStartMb', 'timing.rssStartMb', 'MB'],
  ['rssPeakMb', 'timing.rssPeakMb', 'MB'],
];

/** Measured on this machine. For video, "processed FPS" is how fast the computer worked, not the camera's rate. */
export function TimingPanel({ timing }: { timing: Bag }): ReactNode {
  const { t, formatNumber } = useContent();
  const isVideo = 'processedFps' in timing;
  const rows = [...(isVideo ? VIDEO_ROWS : IMAGE_ROWS), ...SHARED_ROWS];
  const samples = Array.isArray(timing['samplesMs']) ? (timing['samplesMs'] as number[]) : [];
  const show = (value: unknown, unit: string): string =>
    typeof value === 'number' ? `${formatNumber(value)}${unit ? ` ${unit}` : ''}` : t('timing.notAvailable');
  return (
    <section className="card stack" aria-labelledby="timing-heading">
      <h3 id="timing-heading">{t('timing.heading')}</h3>
      <dl className="kv">
        {rows.map(([key, labelKey, unit]) => (
          <div key={`${key}-${labelKey}`} style={{ display: 'contents' }}>
            <dt>{t(labelKey)}</dt>
            <dd className="num">{show(timing[key], unit)}</dd>
          </div>
        ))}
      </dl>
      {samples.length > 0 ? (
        <details>
          <summary>{t('timing.samplesToggle', { count: samples.length })}</summary>
          <ol className="mono">{samples.map((ms, i) => <li key={i}>{formatNumber(ms)} ms</li>)}</ol>
        </details>
      ) : null}
      <p className="muted">{isVideo ? t('timing.fpsNote') : t('timing.note')}</p>
    </section>
  );
}
