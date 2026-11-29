import type { ReactNode } from 'react';
import { useContent } from '../../content/context';

type Bag = Record<string, unknown>;
type Entry =
  | { kind: 'scalar'; label: string; value: string }
  | { kind: 'comparison'; key: string; stats: Bag }
  | { kind: 'shapes'; key: string; shapes: Bag[] }
  | { kind: 'matrix'; key: string; label: string; rows: number[][] };

const isBag = (v: unknown): v is Bag => typeof v === 'object' && v !== null && !Array.isArray(v);
const isMatrix = (v: unknown): v is number[][] =>
  Array.isArray(v) && v.length > 0 && v.every((row) => Array.isArray(row) && row.every((n) => typeof n === 'number'));

function classify(key: string, value: unknown, label: string, format: (n: number) => string): Entry | null {
  if (key === 'numpyVsOpenCV' && isBag(value)) return { kind: 'comparison', key, stats: value };
  if (key === 'shapes' && Array.isArray(value)) return { kind: 'shapes', key, shapes: value.filter(isBag) };
  if (isMatrix(value)) return { kind: 'matrix', key, label, rows: value };
  if (typeof value === 'number') return { kind: 'scalar', label, value: format(value) };
  if (typeof value === 'string') return { kind: 'scalar', label, value };
  if (Array.isArray(value)) {
    return { kind: 'scalar', label, value: value.map((n) => (typeof n === 'number' ? format(n) : String(n))).join(' × ') };
  }
  return null;
}

function Matrix({ rows, caption }: { rows: number[][]; caption: string }): ReactNode {
  const { formatNumber } = useContent();
  return (
    <table className="matrix" style={{ width: 'auto' }}>
      <caption>{caption}</caption>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>
            {row.map((n, j) => (
              <td key={j} className="num">
                {formatNumber(n)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Comparison({ stats }: { stats: Bag }): ReactNode {
  const { t, formatNumber } = useContent();
  const max = Number(stats['maxAbsDiff'] ?? 0);
  const verdict = max === 0 ? 'identical' : max <= 1 ? 'withinOne' : 'differs';
  return (
    <div className="stack">
      <h4>{t('measure.comparison.heading')}</h4>
      <p role="status">{t(`measure.comparison.${verdict}`)}</p>
      <dl className="kv">
        <dt>{t('measure.comparison.maxAbsDiff')}</dt>
        <dd className="num">{formatNumber(max)}</dd>
        <dt>{t('measure.comparison.meanAbsDiff')}</dt>
        <dd className="num">{formatNumber(Number(stats['meanAbsDiff'] ?? 0))}</dd>
        <dt>{t('measure.comparison.differingPixels')}</dt>
        <dd className="num">
          {t('measure.comparison.ofTotal', { count: Number(stats['differingPixels'] ?? 0), total: Number(stats['totalPixels'] ?? 0) })}
        </dd>
      </dl>
    </div>
  );
}

function ShapesTable({ shapes }: { shapes: Bag[] }): ReactNode {
  const { t, formatNumber } = useContent();
  const list = (value: unknown): string => (Array.isArray(value) ? value.map((n) => formatNumber(Number(n))).join(', ') : '');
  const columns = ['index', 'area', 'perimeter', 'bbox', 'centroid'];
  return (
    <div className="scroll-x">
      <table>
        <caption>{t('measure.shapes.caption', { count: shapes.length })}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col">
                {t(`measure.shapes.${c}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shapes.map((shape) => (
            <tr key={String(shape['index'])}>
              <td className="num">{String(shape['index'])}</td>
              <td className="num">{formatNumber(Number(shape['area']))}</td>
              <td className="num">{formatNumber(Number(shape['perimeter']))}</td>
              <td className="num">{list(shape['bbox'])}</td>
              <td className="num">{list(shape['centroid'])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EntryView({ entry }: { entry: Exclude<Entry, { kind: 'scalar' }> }): ReactNode {
  switch (entry.kind) {
    case 'comparison':
      return <Comparison stats={entry.stats} />;
    case 'shapes':
      return <ShapesTable shapes={entry.shapes} />;
    case 'matrix':
      return <Matrix rows={entry.rows} caption={entry.label} />;
  }
}

export function Measurements({ measurements }: { measurements: Bag }): ReactNode {
  const { t, has, formatNumber } = useContent();
  const entries = Object.entries(measurements)
    .map(([key, value]) => classify(key, value, has(`measure.${key}`) ? t(`measure.${key}`) : key, formatNumber))
    .filter((entry): entry is Entry => entry !== null);
  const scalars = entries.filter((e): e is Extract<Entry, { kind: 'scalar' }> => e.kind === 'scalar');
  const others = entries.filter((e): e is Exclude<Entry, { kind: 'scalar' }> => e.kind !== 'scalar');
  return (
    <section className="card stack" aria-labelledby="measure-heading">
      <h3 id="measure-heading">{t('measure.heading')}</h3>
      {scalars.length > 0 ? (
        <dl className="kv">
          {scalars.map(({ label, value }) => (
            <div key={label} style={{ display: 'contents' }}>
              <dt>{label}</dt>
              <dd className="num">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {others.map((entry) => (
        <EntryView key={entry.key} entry={entry} />
      ))}
      {entries.length === 0 ? <p className="muted">{t('measure.none')}</p> : null}
    </section>
  );
}
