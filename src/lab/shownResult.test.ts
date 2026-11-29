import { describe, expect, it } from 'vitest';
import type { ExperimentView, RunRequest } from '../api/schemas';
import { SAMPLES } from '../test/fakeApi';
import type { SourceChoice } from './labContext';
import { MAX_REMEMBERED_FILES, NOTHING_SHOWN, rememberFile, shownReducer, sourceOf, type Shown } from './shownResult';
import type { CatalogState } from './useCatalog';

const shapes = SAMPLES.find((s) => s.id === 'shapes');
if (!shapes) throw new Error('fixture catalog lost the shapes sample');

function view(id: string, input: Partial<ExperimentView['input']> = {}): ExperimentView {
  return {
    experimentId: id, status: 'completed', kind: 'image', operator: 'canny', parameters: { low: 60 },
    createdAt: 'x', completedAt: 'x', progress: { done: 0, total: 0 }, result: null, error: null, frameCount: 0,
    input: {
      source: 'sample', name: 'shapes', sha256: 'ab', bytes: 1, kind: 'image', width: 1, height: 1, channels: 3,
      dtype: 'uint8', fps: null, frames: null, durationSeconds: null, ...input,
    },
  };
}
const fileRun = (file: File): RunRequest => ({ operator: 'sobel', parameters: {}, repeats: 1, source: { kind: 'file', file } });
const ready: CatalogState = { status: 'ready', operators: [], samples: SAMPLES, limits: {} as never };

describe('what is on screen', () => {
  it('choosing a new input clears the reopened settings and the previous picture', () => {
    const opened = shownReducer(NOTHING_SHOWN, { type: 'open', view: view('a'), source: { kind: 'sample', sample: shapes } });
    expect(opened.preset).toEqual({ experimentId: 'a', operator: 'canny', parameters: { low: 60 } });
    const chosen = shownReducer(opened, { type: 'choose', source: { kind: 'sample', sample: shapes } });
    expect(chosen).toEqual({ source: { kind: 'sample', sample: shapes }, preset: null, current: null });
  });

  it('a finished run replaces the picture but keeps the input and the reopened settings', () => {
    const opened = shownReducer(NOTHING_SHOWN, { type: 'open', view: view('a'), source: null });
    const next = shownReducer(opened, { type: 'finished', view: view('b') });
    expect(next.current?.experimentId).toBe('b');
    expect(next.preset?.experimentId).toBe('a');
  });

  it('deleting a result that is not on screen changes nothing at all', () => {
    const state: Shown = { source: null, preset: null, current: view('a') };
    expect(shownReducer(state, { type: 'removed', id: 'other' })).toBe(state);
    expect(shownReducer(state, { type: 'removed', id: 'a' }).current).toBeNull();
  });
});

describe('finding the input of a reopened result', () => {
  it('a sample result gets its sample back; an unknown sample or an unloaded catalog gives none', () => {
    const files = new Map<string, SourceChoice>();
    expect(sourceOf(view('a'), ready, files)).toEqual({ kind: 'sample', sample: shapes });
    expect(sourceOf(view('a', { name: 'gone' }), ready, files)).toBeNull();
    expect(sourceOf(view('a'), { status: 'loading' }, files)).toBeNull();
  });

  it('an upload gets its file back only if this page still holds it', () => {
    const files = new Map<string, SourceChoice>();
    const photo = new File(['x'], 'photo.png');
    rememberFile(files, view('a', { source: 'upload' }), fileRun(photo));
    expect(sourceOf(view('a', { source: 'upload' }), ready, files)).toEqual({ kind: 'file', file: photo, mediaKind: 'image' });
    expect(sourceOf(view('b', { source: 'upload' }), ready, files)).toBeNull();
  });

  it('[STO-07] a page remembers at most the bounded number of files, forgetting the oldest first', () => {
    const files = new Map<string, SourceChoice>();
    for (let i = 0; i <= MAX_REMEMBERED_FILES; i += 1) rememberFile(files, view(`e${i}`, { source: 'upload' }), fileRun(new File([], `${i}.png`)));
    expect(files.size).toBe(MAX_REMEMBERED_FILES);
    expect(files.has('e0')).toBe(false);
    expect(files.has(`e${MAX_REMEMBERED_FILES}`)).toBe(true);
  });

  it('sample runs are never stored as files', () => {
    const files = new Map<string, SourceChoice>();
    rememberFile(files, view('a'), { operator: 'canny', parameters: {}, repeats: 1, source: { kind: 'sample', id: 'shapes' } });
    expect(files.size).toBe(0);
  });
});
