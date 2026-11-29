import { useEffect, useState, type ReactNode } from 'react';
import { ApiError, isAbort, type ApiClient } from '../../api/client';
import type { Layer, PixelInfo } from '../../api/schemas';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';

interface Props {
  readonly api: ApiClient;
  readonly experimentId: string;
  readonly layer: Layer;
  readonly x: number;
  readonly y: number;
  readonly frame?: number;
}

const DEBOUNCE_MS = 60;

/** Fetches one pixel (debounced, abortable). Keeps showing the previous pixel while the next one loads. */
interface PixelState {
  readonly pixel: PixelInfo | null;
  readonly problem: string | null;
}

function usePixel({ api, experimentId, layer, x, y, frame }: Props): PixelState {
  const { t, has } = useContent();
  const [pixel, setPixel] = useState<PixelInfo | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api.pixel(experimentId, { x, y, layer, frame }, controller.signal).then(
        (next) => {
          if (controller.signal.aborted) return; // replaced meanwhile: a late answer must not overwrite the newer one
          setPixel(next);
          setProblem(null);
        },
        (error: unknown) => {
          if (controller.signal.aborted || isAbort(error)) return;
          setProblem(describeError(error instanceof ApiError ? error : new ApiError('network'), t, has));
        },
      );
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, experimentId, x, y, layer, frame, t, has]);

  return { pixel, problem };
}

function PixelValues({ pixel }: { pixel: PixelInfo }): ReactNode {
  const { t } = useContent();
  return (
    <dl className="kv">
      <dt>{t('pixel.position')}</dt>
      <dd className="mono">
        ({pixel.x}, {pixel.y})
      </dd>
      {pixel.bgr && pixel.rgb ? (
        <>
          <dt>{t('pixel.rgb')}</dt>
          <dd className="mono">
            {pixel.rgb.join(', ')}{' '}
            <span className="swatch" aria-hidden="true" style={{ background: `rgb(${pixel.rgb.join(',')})` }} />
          </dd>
          <dt>{t('pixel.bgr')}</dt>
          <dd className="mono">{pixel.bgr.join(', ')}</dd>
          <dt>{t('pixel.hsv')}</dt>
          <dd className="mono">{pixel.hsv?.join(', ')}</dd>
        </>
      ) : null}
      <dt>{t('pixel.gray')}</dt>
      <dd className="mono">{pixel.gray}</dd>
    </dl>
  );
}

function Neighbourhood({ rows }: { rows: PixelInfo['neighbourhood'] }): ReactNode {
  const { t } = useContent();
  return (
    <table className="matrix" style={{ width: 'auto' }}>
      <caption>{t('pixel.neighbourhood')}</caption>
      <tbody>
        {rows.map((row, rowIndex) => (
          <tr key={rowIndex}>
            {row.map((value, columnIndex) => {
              const centre = rowIndex === 1 && columnIndex === 1;
              return (
                <td
                  key={columnIndex}
                  className="num"
                  aria-current={centre ? 'true' : undefined}
                  style={centre ? { fontWeight: 700, outline: '2px solid var(--marker)' } : undefined}
                >
                  {value === null ? t('pixel.outside') : value}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Everything the lab knows about one pixel: colour in three spaces, gray, and its 3x3 neighbourhood. */
export function PixelReadout(props: Props): ReactNode {
  const { t } = useContent();
  const { pixel, problem } = usePixel(props);
  const summary = pixel?.rgb
    ? t('pixel.summary', { x: pixel.x, y: pixel.y, r: pixel.rgb[0], g: pixel.rgb[1], b: pixel.rgb[2], gray: pixel.gray })
    : '';
  return (
    <section className="card stack" aria-labelledby="pixel-heading">
      <h3 id="pixel-heading">{t('pixel.heading')}</h3>
      <p className="visually-hidden" aria-live="polite">
        {summary}
      </p>
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      {pixel ? (
        <div className="row" style={{ alignItems: 'flex-start' }}>
          <PixelValues pixel={pixel} />
          <Neighbourhood rows={pixel.neighbourhood} />
        </div>
      ) : (
        <p>{t('pixel.loading')}</p>
      )}
    </section>
  );
}
