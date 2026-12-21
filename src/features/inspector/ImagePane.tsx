import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react';
import type { Layer } from '../../api/schemas';
import { useContent } from '../../content/context';

export type Zoom = 'fit' | 1 | 2 | 4 | 8;
export interface Size {
  readonly width: number;
  readonly height: number;
}
export interface Cursor {
  readonly x: number;
  readonly y: number;
}

interface Props {
  readonly layer: Layer;
  readonly src: string;
  readonly alt: string;
  readonly heading: string;
  readonly selected: boolean;
  readonly hidden?: boolean;
  readonly zoom: Zoom;
  readonly cursor: Cursor | null;
  readonly onSize: (layer: Layer, size: Size) => void;
  readonly onPick: (layer: Layer, cursor: Cursor) => void;
  readonly onNudge: (layer: Layer, dx: number, dy: number) => void;
}

const ARROWS: Record<string, readonly [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

/** Map a pointer position over the displayed image back to a pixel of the real picture. */
function pixelAt(event: MouseEvent<HTMLButtonElement>, natural: Size): Cursor | null {
  const image = event.currentTarget.querySelector('img');
  const box = image?.getBoundingClientRect();
  if (!box || box.width === 0 || box.height === 0) return null;
  const clampTo = (value: number, limit: number): number => Math.min(limit - 1, Math.max(0, Math.floor(value)));
  return {
    x: clampTo(((event.clientX - box.left) / box.width) * natural.width, natural.width),
    y: clampTo(((event.clientY - box.top) / box.height) * natural.height, natural.height),
  };
}

function imageStyle(zoom: Zoom, natural: Size | null): { width?: string; maxWidth?: string } {
  if (zoom === 'fit') return { width: '100%', maxWidth: natural ? `${natural.width * 8}px` : undefined };
  return { width: natural ? `${natural.width * zoom}px` : undefined };
}

function markerStyle(cursor: Cursor | null, natural: Size | null): { left: string; top: string } | null {
  if (!cursor || !natural) return null;
  return {
    left: `${((cursor.x + 0.5) / natural.width) * 100}%`,
    top: `${((cursor.y + 0.5) / natural.height) * 100}%`,
  };
}

function keepPixelVisible(frame: HTMLElement, marker: HTMLElement): void {
  const bounds = frame.getBoundingClientRect();
  const point = marker.getBoundingClientRect();
  const x = point.left + point.width / 2 - bounds.left;
  const y = point.top + point.height / 2 - bounds.top;
  if (x < 0 || x >= frame.clientWidth) frame.scrollLeft += x - frame.clientWidth / 2;
  if (y < 0 || y >= frame.clientHeight) frame.scrollTop += y - frame.clientHeight / 2;
}

export function ImagePane(props: Props): ReactNode {
  const { layer, src, alt, heading, selected, hidden, zoom, cursor, onSize, onPick, onNudge } = props;
  const { t } = useContent();
  const [natural, setNatural] = useState<Size | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  const markerRef = useRef<HTMLSpanElement>(null);
  const marker = selected ? markerStyle(cursor, natural) : null;
  const markerX = marker?.left;
  const markerY = marker?.top;
  useEffect(() => {
    if (!hidden && frame.current && markerRef.current) keepPixelVisible(frame.current, markerRef.current);
  }, [hidden, zoom, markerX, markerY]);

  const click = (event: MouseEvent<HTMLButtonElement>): void => {
    if (!natural) return;
    const picked = event.detail === 0 ? cursor : pixelAt(event, natural);
    if (picked) onPick(layer, picked);
  };
  const key = (event: KeyboardEvent<HTMLButtonElement>): void => {
    const arrow = ARROWS[event.key];
    if (!arrow) return;
    event.preventDefault();
    const step = event.shiftKey ? 10 : 1;
    onNudge(layer, arrow[0] * step, arrow[1] * step);
  };
  return (
    <figure hidden={hidden} style={{ margin: 0 }}>
      <figcaption>
        <h4>{heading}</h4>
      </figcaption>
      <div className="pane-frame" data-selected={selected} ref={frame}>
        <button
          type="button"
          className="pane-hit pane-stage"
          aria-label={t('inspector.paneButton', { label: heading, alt })}
          aria-pressed={selected}
          onClick={click}
          onKeyDown={key}
        >
          <span className="pane-picture" style={imageStyle(zoom, natural)}>
            <img src={src} alt="" onLoad={(event) => {
              const size = { width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight };
              setNatural(size);
              onSize(layer, size);
            }} />
            {marker ? <span ref={markerRef} className="pane-marker" style={marker} data-testid={`marker-${layer}`} /> : null}
          </span>
        </button>
      </div>
      {natural ? (
        <figcaption className="muted mono">{t('inspector.paneSize', { width: natural.width, height: natural.height })}</figcaption>
      ) : null}
    </figure>
  );
}
