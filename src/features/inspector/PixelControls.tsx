import { useId, type ReactNode } from 'react';
import type { Layer } from '../../api/schemas';
import { useContent } from '../../content/context';
import type { Cursor, Zoom } from './ImagePane';

export type ComparisonLayout = 'both' | 'single';

interface Props {
  readonly layer: Layer;
  readonly cursor: Cursor;
  readonly max: { readonly width: number; readonly height: number };
  readonly zoom: Zoom;
  readonly layout?: ComparisonLayout;
  readonly onLayout?: (layout: ComparisonLayout) => void;
  readonly onLayer: (layer: Layer) => void;
  readonly onCursor: (cursor: Cursor) => void;
  readonly onZoom: (zoom: Zoom) => void;
}

const ZOOMS: Zoom[] = ['fit', 1, 2, 4, 8];

/** Keyboard and screen-reader route to everything the mouse can do on the pictures. */
export function PixelControls({
  layer, cursor, max, zoom, layout, onLayout, onLayer, onCursor, onZoom,
}: Props): ReactNode {
  const { t } = useContent();
  const id = useId();
  const clampTo = (value: string, limit: number): number =>
    Math.min(limit - 1, Math.max(0, Math.trunc(Number(value) || 0)));
  return (
    <div className="card stack">
      <p className="muted">{t('pixel.hint')}</p>
      <div className="row">
        <div className="param">
          <label htmlFor={`${id}-x`}>{t('pixel.x')}</label>
          <input id={`${id}-x`} type="number" min={0} max={max.width - 1} value={cursor.x} onChange={(e) => onCursor({ x: clampTo(e.target.value, max.width), y: cursor.y })} />
        </div>
        <div className="param">
          <label htmlFor={`${id}-y`}>{t('pixel.y')}</label>
          <input id={`${id}-y`} type="number" min={0} max={max.height - 1} value={cursor.y} onChange={(e) => onCursor({ x: cursor.x, y: clampTo(e.target.value, max.height) })} />
        </div>
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
          <legend>{t('pixel.layer')}</legend>
          {(['source', 'output'] as const).map((value) => (
            <label key={value} style={{ marginInlineEnd: '1rem', whiteSpace: 'nowrap' }}>
              <input type="radio" name={`${id}-layer`} checked={layer === value} onChange={() => onLayer(value)} /> {t(`pixel.layer.${value}`)}
            </label>
          ))}
        </fieldset>
        <div className="param">
          <label htmlFor={`${id}-zoom`}>{t('inspector.zoom')}</label>
          <select id={`${id}-zoom`} value={String(zoom)} onChange={(e) => onZoom(e.target.value === 'fit' ? 'fit' : (Number(e.target.value) as Zoom))}>
            {ZOOMS.map((z) => (
              <option key={String(z)} value={String(z)}>
                {z === 'fit' ? t('inspector.zoom.fit') : t('inspector.zoom.percent', { percent: z * 100 })}
              </option>
            ))}
          </select>
        </div>
        {onLayout ? (
          <div className="param">
            <label htmlFor={`${id}-layout`}>{t('inspector.comparison')}</label>
            <select id={`${id}-layout`} value={layout}
              onChange={(e) => onLayout(e.target.value === 'single' ? 'single' : 'both')}>
              <option value="both">{t('inspector.comparison.both')}</option>
              <option value="single">{t('inspector.comparison.single')}</option>
            </select>
          </div>
        ) : null}
      </div>
    </div>
  );
}
