import type { ReactNode } from 'react';
import { useContent } from '../../content/context';

type Bag = Record<string, unknown>;
type Entry =
  | { kind: 'scalar'; label: string; value: string }
  | { kind: 'comparison'; key: string; stats: Bag }
  | { kind: 'shapes'; key: string; shapes: Bag[] }
  | { kind: 'matrix'; key: string; label: string; rows: number[][] }
  | { kind: 'rows'; key: 'top5' | 'detections' | 'preprocessSteps'; rows: Bag[] };

const ROW_TABLES = new Set(['top5', 'detections', 'preprocessSteps']);
type Words = { yes: string; no: string; none: string };

const isBag = (v: unknown): v is Bag => typeof v === 'object' && v !== null && !Array.isArray(v);
const isMatrix = (v: unknown): v is number[][] =>
  Array.isArray(v) && v.length > 0 && v.every((row) => Array.isArray(row) && row.every((n) => typeof n === 'number'));

interface Describe {
  readonly label: string;
  readonly format: (n: number) => string;
  readonly words: Words;
}

/** Values that need their own table or block, by key: the NumPy comparison, shapes, lesson tables, matrices. */
function structured(key: string, value: unknown, label: string): Entry | null {
  if (key === 'numpyVsOpenCV' && isBag(value)) return { kind: 'comparison', key, stats: value };
  if (key === 'shapes' && Array.isArray(value)) return { kind: 'shapes', key, shapes: value.filter(isBag) };
  if (ROW_TABLES.has(key) && Array.isArray(value)) {
    return { kind: 'rows', key: key as 'top5' | 'detections' | 'preprocessSteps', rows: value.filter(isBag) };
  }
  return isMatrix(value) ? { kind: 'matrix', key, label, rows: value } : null;
}

/** A single value as text: yes/no, "not available", a formatted number, or a list of numbers. */
function scalarText(value: unknown, { format, words }: Describe): string | null {
  if (typeof value === 'boolean') return value ? words.yes : words.no;
  if (value === null) return words.none;
  if (typeof value === 'number') return format(value);
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.map((n) => (typeof n === 'number' ? format(n) : String(n))).join(' × ');
  return null;
}

function classify(key: string, value: unknown, describe: Describe): Entry | null {
  const special = structured(key, value, describe.label);
  if (special) return special;
  const text = scalarText(value, describe);
  return text === null ? null : { kind: 'scalar', label: describe.label, value: text };
}

function Matrix({ rows, caption }: { rows: number[][]; caption: string }): ReactNode {
  const { formatNumber } = useContent();
  return (
    <div className="scroll-x">
      <table className="matrix">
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
    </div>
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

const numbers = (value: unknown, format: (n: number) => string): string =>
  Array.isArray(value) ? value.map((n) => (typeof n === 'number' ? format(n) : String(n))).join(', ') : '';

/** The classifier's five best classes, the detector's boxes, or what each preprocessing step did. */
function RowsTable({ entry }: { entry: Extract<Entry, { kind: 'rows' }> }): ReactNode {
  const { t, has, formatNumber } = useContent();
  const percent = (value: unknown): string => `${formatNumber(Math.round(Number(value) * 10000) / 100)} %`;
  const layouts: Record<typeof entry.key, { columns: string[]; cells: (row: Bag) => string[] }> = {
    top5: {
      columns: ['rank', 'label', 'logit', 'probability'],
      cells: (row) => [String(row['rank']), String(row['label']), formatNumber(Number(row['logit'])), percent(row['probability'])],
    },
    detections: {
      columns: ['label', 'score', 'box'],
      cells: (row) => [String(row['label']), formatNumber(Number(row['score'])), numbers(row['box'], formatNumber)],
    },
    preprocessSteps: {
      columns: ['step', 'shape', 'layout', 'centerPixel'],
      cells: (row) => {
        const step = `measure.step.${String(row['step'])}`;
        return [has(step) ? t(step) : String(row['step']), String((row['shape'] as unknown[]).join(' × ')),
          `${String(row['layout'])}, ${String(row['dtype'])}`, numbers(row['centerPixel'], formatNumber)];
      },
    },
  };
  const { columns, cells } = layouts[entry.key];
  return (
    <div className="scroll-x">
      <table>
        <caption>{t(`measure.${entry.key}.caption`, { count: entry.rows.length })}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col">
                {t(`measure.${entry.key}.${c}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {entry.rows.map((row, i) => (
            <tr key={i}>
              {cells(row).map((cell, j) => (
                <td key={j} className={j === 0 ? undefined : 'num'}>
                  {cell}
                </td>
              ))}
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
    case 'rows':
      return <RowsTable entry={entry} />;
  }
}

export function Measurements({ measurements }: { measurements: Bag }): ReactNode {
  const { t, has, formatNumber } = useContent();
  const words = { yes: t('measure.yes'), no: t('measure.no'), none: t('timing.notAvailable') };
  const entries = Object.entries(measurements)
    .map(([key, value]) =>
      classify(key, value, { label: has(`measure.${key}`) ? t(`measure.${key}`) : key, format: formatNumber, words }),
    )
    .filter((entry): entry is Entry => entry !== null);
  const scalars = entries.filter((e): e is Extract<Entry, { kind: 'scalar' }> => e.kind === 'scalar');
  const others = entries.filter((e): e is Exclude<Entry, { kind: 'scalar' }> => e.kind !== 'scalar');
  return (
    <section className="card stack" aria-labelledby="measure-heading">
      <h3 id="measure-heading">{t('measure.heading')}</h3>
      {Array.isArray(measurements['top5']) ? <p>{t('measure.classifierInterpretation')}</p> : null}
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
