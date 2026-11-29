import type { ReactNode } from 'react';
import type { EvaluationView } from '../../api/schemas';
import { useContent } from '../../content/context';

type Cell = string | number | boolean | null;

/** A displayable string for an untyped provenance value; objects and missing values become empty text. */
const text = (value: unknown): string => (typeof value === 'string' || typeof value === 'number' ? String(value) : '');

function CellText({ value }: { value: Cell }): ReactNode {
  const { t, has, formatNumber } = useContent();
  if (value === null) return t('harness.na');
  if (typeof value === 'number') return formatNumber(value);
  if (typeof value === 'boolean') return String(value);
  return has(`harness.value.${value}`) ? t(`harness.value.${value}`) : value;
}

function ResultTable({ table }: { table: EvaluationView['tables'][number] }): ReactNode {
  const { t, has } = useContent();
  const caption = has(`harness.table.${table.id}`) ? t(`harness.table.${table.id}`) : table.id;
  return (
    <div className="scroll-x">
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>
            {table.columns.map((column) => (
              <th key={column} scope="col">
                {has(`harness.col.${column}`) ? t(`harness.col.${column}`) : column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((value, columnIndex) => (
                <td key={columnIndex} className={typeof value === 'number' || value === null ? 'num' : undefined}>
                  <CellText value={value} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Gallery({ items }: { items: EvaluationView['gallery'] }): ReactNode {
  const { t, has } = useContent();
  if (items.length === 0) return null;
  return (
    <div className="panes">
      {items.map((item) => (
        <figure key={item.id} style={{ margin: 0 }}>
          <img
            src={item.dataUri}
            alt={has(`harness.gallery.${item.id}.alt`) ? t(`harness.gallery.${item.id}.alt`) : item.id}
            style={{ width: '100%', imageRendering: 'pixelated', border: '1px solid var(--border)' }}
          />
          <figcaption className="muted">
            {has(`harness.gallery.${item.id}.caption`) ? t(`harness.gallery.${item.id}.caption`) : ''}
          </figcaption>
        </figure>
      ))}
    </div>
  );
}

/** Tables, pictures and provenance of one finished evaluation suite. */
export function EvaluationResult({ result, exportUrl }: { result: EvaluationView; exportUrl: string }): ReactNode {
  const { t, formatNumber } = useContent();
  const env = result.environment;
  return (
    <div className="stack" aria-live="polite">
      <p className="muted">
        {t('harness.provenance', {
          seconds: formatNumber(result.elapsedSeconds),
          opencv: text(env['opencv']),
          numpy: text(env['numpy']),
          python: text(env['python']),
        })}
      </p>
      {result.tables.map((table) => (
        <ResultTable key={table.id} table={table} />
      ))}
      <Gallery items={result.gallery} />
      <a href={exportUrl} download>
        {t('harness.export')}
      </a>
    </div>
  );
}
