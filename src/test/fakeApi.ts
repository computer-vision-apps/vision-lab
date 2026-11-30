import { vi, type Mock } from 'vitest';
import { ApiError, type ApiClient, type PixelQuery } from '../api/client';
import type {
  EvaluationView,
  ExperimentView,
  FrameView,
  Limits,
  OperatorInfo,
  RunRequest,
  SampleInfo,
} from '../api/schemas';
import catalog from '../../tests/fixtures/catalog.json';

export const OPERATORS = catalog.operators as unknown as OperatorInfo[];
export const LIMITS: Limits = {
  imageBytes: 10 * 1024 * 1024,
  videoBytes: 25 * 1024 * 1024,
  imageSide: 4096,
  imagePixels: 16_000_000,
  videoSide: 960,
  videoSeconds: 10,
  videoFrames: 300,
  storedFrames: 90,
  timingRepeats: 20,
  experimentsPerSession: 12,
  mode: 'local',
  retentionMinutes: 30,
};

const VIDEO_SAMPLES = new Set(['moving-blob', 'moving-blob-webm', 'motorway-clip']);
const SYNTHETIC_SAMPLES = new Set(['shapes', 'lines-noise', 'uneven-light', 'card-perspective', 'tiny-pattern', 'gradient-ramp', 'moving-blob', 'moving-blob-webm']);

function suggestionFor(id: string): SampleInfo['suggested'] {
  if (id === 'shapes') return { operator: 'contours', parameters: { threshold: 0, invert: true, min_area: 50 } };
  if (VIDEO_SAMPLES.has(id)) return { operator: 'video_motion', parameters: { every_nth: 2, history: 60 } };
  return { operator: 'canny', parameters: { low: 50, high: 150 } };
}

export const SAMPLES: SampleInfo[] = catalog.samples.map((id) => ({
  id,
  kind: VIDEO_SAMPLES.has(id) ? 'video' : 'image',
  width: 320,
  height: 240,
  frames: VIDEO_SAMPLES.has(id) ? 120 : null,
  fps: VIDEO_SAMPLES.has(id) ? 30 : null,
  bytes: 4321,
  sha256: 'ab'.repeat(32),
  ...(SYNTHETIC_SAMPLES.has(id)
    ? { origin: 'synthetic' as const, license: 'project-generated', source: 'synthetic.test()', author: null, attribution: null, licenseUrl: null }
    : {
        origin: 'real' as const,
        license: 'CC0',
        source: `https://commons.wikimedia.org/wiki/File:${id}.jpg`,
        author: 'A. Photographer',
        attribution: `“${id}.jpg” by A. Photographer, CC0, via Wikimedia Commons.`,
        licenseUrl: 'https://creativecommons.org/publicdomain/zero/1.0/',
      }),
  suggested: suggestionFor(id),
}));

type Phase = 'complete' | 'hang';
export interface FakeOptions {
  /** What a newly created experiment does: finish at once, or stay in `processing` until cancelled. */
  behavior?: (request: RunRequest) => Phase | ApiError;
  catalogError?: ApiError;
  histogramError?: boolean;
}

export type FakeApi = ApiClient & {
  [K in keyof ApiClient]: ApiClient[K] extends (...args: infer A) => infer R ? Mock<(...args: A) => R> : ApiClient[K];
};

const inputOf = (request: RunRequest): ExperimentView['input'] => ({
  source: request.source.kind === 'sample' ? 'sample' : 'upload',
  name: request.source.kind === 'sample' ? request.source.id : 'upload',
  sha256: 'cd'.repeat(32),
  bytes: 2048,
  kind: OPERATORS.find((o) => o.id === request.operator)?.kind ?? 'image',
  width: 320,
  height: 240,
  channels: 3,
  dtype: 'uint8',
  fps: isVideo(request.operator) ? 30 : null,
  frames: isVideo(request.operator) ? 120 : null,
  durationSeconds: isVideo(request.operator) ? 4 : null,
});

const isVideo = (operator: string): boolean => operator.startsWith('video') || operator.startsWith('flow');

/** What the lesson operators report, shaped like the backend's measurements. */
const LESSON_MEASUREMENTS: Record<string, Record<string, unknown>> = {
  nn_classify: {
    model: 'mobilenetv2',
    preprocessSteps: [
      { step: 'decoded', shape: [240, 320, 3], dtype: 'uint8', layout: 'HWC BGR', centerPixel: [30, 60, 90] },
      { step: 'normalized', shape: [224, 224, 3], dtype: 'float32', layout: 'HWC RGB', centerPixel: [-0.5, 0.25, 1.5] },
    ],
    logitRange: [-9.5, 16.25],
    probabilitySum: 1,
    top5: [
      { rank: 1, classId: 282, label: 'tiger cat', logit: 16.25, probability: 0.634929 },
      { rank: 2, classId: 281, label: 'tabby', logit: 15.04, probability: 0.183142 },
    ],
    preprocessMs: 1.5, inferenceMs: 40.25, postprocessMs: 0.5,
  },
  nn_detect: {
    model: 'yolox-nano',
    boxesAboveConfidence: 33,
    boxesAfterNms: 2,
    nmsNumpyMatchesOpenCV: true,
    detections: [
      { label: 'car', score: 0.8049, box: [360.5, 540.75, 89, 82.5] },
      { label: 'stop sign', score: 0.309, box: [1042.25, 245, 42.5, 46] },
    ],
  },
  keypoints_homography: { inliers: 289, cornerErrorPx: null, homographyEstimated: null, dltWithinTolerance: false },
};

function completedView(id: string, request: RunRequest): ExperimentView {
  const video = isVideo(request.operator);
  const lesson = LESSON_MEASUREMENTS[request.operator];
  const measurements: Record<string, unknown> = video
    ? { processedFrames: 20, framesWithDetection: 15, sampledFrames: 20 }
    : lesson ?? {
        shapeCount: 2,
        reported: 2,
        shapes: [
          { index: 0, area: 1200.5, perimeter: 131.2, bbox: [10, 20, 40, 30], centroid: [30.5, 35.5] },
          { index: 1, area: 300, perimeter: 70, bbox: [60, 20, 20, 15], centroid: [70, 27] },
        ],
        numpyVsOpenCV: { maxAbsDiff: request.operator === 'resize' ? 1 : 0, meanAbsDiff: 0.01, differingPixels: 3, totalPixels: 76800 },
        kernel: [[0, -1, 0], [-1, 5, -1], [0, -1, 0]],
        outputSize: [160, 120],
      };
  const timing: Record<string, unknown> = video
    ? {
        processedFrames: 20, sampledEvery: 2, sourceFps: 30, wallSeconds: 0.5, processingSeconds: 0.2,
        processedFps: 100, endToEndFps: 40, videoSecondsPerWallSecond: 2.67, medianMs: 2, p95Ms: null, maxMs: 4,
        cpuSeconds: 0.4, rssStartMb: 100, rssPeakMb: 110,
      }
    : {
        repeats: request.repeats, warmupMs: 9.5, samplesMs: [3.1, 2.9, 3.0], medianMs: 3, minMs: 2.9, maxMs: 3.1, meanMs: 3,
        cpuSeconds: 0.03, rssStartMb: 75, rssPeakMb: 76,
      };
  return {
    experimentId: id,
    status: 'completed',
    kind: video ? 'video' : 'image',
    operator: request.operator,
    parameters: request.parameters,
    createdAt: '2026-11-10T22:00:00+00:00',
    completedAt: '2026-11-10T22:00:01+00:00',
    input: inputOf(request),
    progress: { done: video ? 20 : 0, total: video ? 20 : 0 },
    result: { measurements, timing, outputDigest: 'ef'.repeat(32) },
    error: null,
    frameCount: video ? 20 : 0,
  };
}

export function makeFakeApi(options: FakeOptions = {}): FakeApi {
  const store = new Map<string, ExperimentView>();
  const requests = new Map<string, RunRequest>();
  const polls = new Map<string, number>();
  let counter = 0;
  const fail = (error: ApiError): Promise<never> => Promise.reject(error);

  const api: ApiClient = {
    limits: vi.fn(() => (options.catalogError ? fail(options.catalogError) : Promise.resolve(LIMITS))),
    operators: vi.fn(() => Promise.resolve(OPERATORS)),
    samples: vi.fn(() => Promise.resolve(SAMPLES)),
    createExperiment: vi.fn((request: RunRequest) => {
      const outcome = options.behavior?.(request) ?? 'complete';
      if (outcome instanceof ApiError) return fail(outcome);
      const id = `exp${String(++counter).padStart(3, '0')}`;
      requests.set(id, request);
      const view = completedView(id, request);
      store.set(id, outcome === 'hang' ? { ...view, status: 'processing', result: null, completedAt: null } : view);
      return Promise.resolve({ experimentId: id });
    }),
    experiment: vi.fn((id: string) => {
      const view = store.get(id);
      if (!view) return fail(new ApiError('not_found', {}, 404));
      if (view.status === 'processing') {
        const seen = (polls.get(id) ?? 0) + 1;
        polls.set(id, seen);
        return Promise.resolve({ ...view, progress: { done: Math.min(seen, 9), total: 10 } });
      }
      return Promise.resolve(view);
    }),
    experiments: vi.fn(() => Promise.resolve([...store.values()].reverse())),
    cancel: vi.fn((id: string) => {
      const view = store.get(id);
      if (!view) return fail(new ApiError('not_found', {}, 404));
      const cancelled: ExperimentView = { ...view, status: 'cancelled' };
      store.set(id, cancelled);
      return Promise.resolve(cancelled);
    }),
    remove: vi.fn((id: string) => {
      store.delete(id);
      return Promise.resolve();
    }),
    pixel: vi.fn((_id: string, { x, y }: PixelQuery) =>
      Promise.resolve({
        x, y, gray: (x + y) % 256,
        neighbourhood: [[null, 1, 2], [3, 4, 5], [6, 7, 8]],
        bgr: [30, 20, 10] as [number, number, number], rgb: [10, 20, 30] as [number, number, number],
        hsv: [100, 50, 30] as [number, number, number],
      }),
    ),
    histogram: vi.fn(() =>
      options.histogramError
        ? fail(new ApiError('network'))
        : Promise.resolve({
            bins: 256, total: 76800,
            channels: Object.fromEntries(['blue', 'green', 'red', 'gray'].map((c) => [c, Array.from({ length: 256 }, (_, i) => (i % 7) * 10)])),
          }),
    ),
    frames: vi.fn((id: string) =>
      Promise.resolve<FrameView[]>(
        Array.from({ length: 20 }, (_, i) => ({
          position: i, index: i * 2, timeSeconds: (i * 2) / 30,
          measurements: requests.get(id)?.operator.startsWith('flow')
            ? { index: i * 2, tracked: 150 - i, lost: i === 3 ? 104 : 1, medianStepPx: i === 0 ? null : 2.5 }
            : i % 5 === 4 ? { centroid: null, blobCount: 0 } : { centroid: [80 + i, 60 - i], blobCount: 1 },
        })),
      ),
    ),
    suites: vi.fn(() => Promise.resolve(catalog.suites.map((id) => ({ id, hasResult: false })))),
    runSuite: vi.fn((id: string) => {
      const tables = Object.entries(catalog.tables as Record<string, string[]>)
        .slice(0, 2)
        .map(([tableId, columns]) => ({ id: tableId, columns, rows: [columns.map((_, i) => (i === 0 ? catalog.tableValues[0] ?? 'x' : i % 2 ? 0.5 : null))] }));
      const gallery = catalog.gallery.slice(0, 1).map((g) => ({ id: g, dataUri: 'data:image/png;base64,iVBORw0KGgo=' }));
      const result: EvaluationView = {
        suite: id, generatedAtUtc: '2026-11-10T22:00:00Z', elapsedSeconds: 0.42,
        environment: { opencv: '4.14.0', numpy: '2.5.4', python: '3.13.15' }, tables, gallery,
      };
      return Promise.resolve(result);
    }),
    suiteExportUrl: (id) => `/export/${id}`,
    pictureUrl: (id, layer, frame) => `/fake/${id}/${layer}${frame === undefined ? '' : `?frame=${frame}`}`,
    samplePreviewUrl: (id) => `/fake/sample/${id}`,
    manifestUrl: (id) => `/fake/${id}/manifest`,
  };
  return api as FakeApi;
}
