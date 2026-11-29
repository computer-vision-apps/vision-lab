import { useState } from 'react';
import type { Layer } from '../../api/schemas';
import type { Cursor, Size, Zoom } from './ImagePane';

const clamp = (c: Cursor, size: Size): Cursor => ({
  x: Math.min(size.width - 1, Math.max(0, c.x)),
  y: Math.min(size.height - 1, Math.max(0, c.y)),
});

/** Which picture is read, the zoom, and the pixel cursor (kept inside whichever picture is selected). */
export function useInspectorView() {
  const [layer, setLayer] = useState<Layer>('output');
  const [zoom, setZoom] = useState<Zoom>('fit');
  const [cursor, setCursor] = useState<Cursor | null>(null);
  const [sizes, setSizes] = useState<Partial<Record<Layer, Size>>>({});

  const size = sizes[layer] ?? { width: 1, height: 1 };
  const here = clamp(cursor ?? { x: Math.floor(size.width / 2), y: Math.floor(size.height / 2) }, size);
  const onSize = (which: Layer, next: Size): void => setSizes((previous) => ({ ...previous, [which]: next }));
  const pick = (which: Layer, next: Cursor): void => {
    setLayer(which);
    setCursor(clamp(next, sizes[which] ?? size));
  };
  const nudge = (which: Layer, dx: number, dy: number): void => pick(which, { x: here.x + dx, y: here.y + dy });

  return { layer, setLayer, zoom, setZoom, here, size, onSize, pick, nudge };
}
