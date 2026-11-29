import { useEffect, useState, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { HistogramView, Layer } from '../../api/schemas';
import { useContent } from '../../content/context';

interface Props {
  readonly api: ApiClient;
  readonly experimentId: string;
  readonly layer: Layer;
  readonly frame?: number;
}

const BINS_PER_ROW = 16;
const ORDER = ['blue', 'green', 'red', 'gray'];

function binTotals(counts: readonly number[]): number[] {
  const size = counts.length / BINS_PER_ROW;
  const sum = (values: readonly number[]): number => values.reduce((a, b) => a + b, 0);
  return Array.from({ length: BINS_PER_ROW }, (_, bin) => sum(counts.slice(bin * size, (bin + 1) * size)));
}

/** Bar heights use a square-root scale so a few dominant levels do not flatten everything else. */
function Chart({ counts, label }: { counts: readonly number[]; label: string }): ReactNode {
  const peak = Math.max(1, ...counts);
  return (
    <svg viewBox="0 0 256 80" role="img" aria-label={label} preserveAspectRatio="none">
      {counts.map((count, level) => {
        const height = Math.sqrt(count / peak) * 78;
        return <rect key={level} x={level} y={80 - height} width="1" height={height} fill="currentColor" />;
      })}
    </svg>
  );
}

export function Histogram({ api, experimentId, layer, frame }: Props): ReactNode {
  const { t, formatNumber } = useContent();
  const [data, setData] = useState<HistogramView | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api.histogram(experimentId, layer, frame, controller.signal).then(
      (view) => {
        setData(view);
        setFailed(false);
      },
      () => !controller.signal.aborted && setFailed(true),
    );
    return () => controller.abort();
  }, [api, experimentId, layer, frame]);

  const channels = data ? ORDER.filter((name) => name in data.channels) : [];
  return (
    <section className="card stack" aria-labelledby="hist-heading">
      <h3 id="hist-heading">{t('histogram.heading')}</h3>
      <p className="muted">{t('histogram.caption')}</p>
      {failed ? <p className="field-error">{t('histogram.failed')}</p> : null}
      {data ? (
        <>
          <div className="spark-grid">
            {channels.map((name) => (
              <figure key={name} className="spark" style={{ margin: 0 }}>
                <figcaption>{t(`histogram.channel.${name}`)}</figcaption>
                <Chart counts={data.channels[name] ?? []} label={t('histogram.chartLabel', { channel: t(`histogram.channel.${name}`), total: formatNumber(data.total) })} />
              </figure>
            ))}
          </div>
          <details>
            <summary>{t('histogram.tableToggle')}</summary>
            <div className="scroll-x">
              <table>
                <caption>{t('histogram.tableCaption', { size: 256 / BINS_PER_ROW })}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t('histogram.table.range')}</th>
                    {channels.map((name) => <th key={name} scope="col">{t(`histogram.channel.${name}`)}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {Array.from({ length: BINS_PER_ROW }, (_, bin) => (
                    <tr key={bin}>
                      <th scope="row">{t('histogram.table.rangeValue', { from: bin * 16, to: bin * 16 + 15 })}</th>
                      {channels.map((name) => <td key={name} className="num">{formatNumber(binTotals(data.channels[name] ?? [])[bin] ?? 0)}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      ) : failed ? null : (
        <p>{t('common.loading')}</p>
      )}
    </section>
  );
}
