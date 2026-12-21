import { z } from 'zod';

const scalar = z.union([z.string(), z.number(), z.boolean()]);
export type Scalar = z.infer<typeof scalar>;
export type ParamValues = Record<string, Scalar>;

export const paramSchema = z.object({
  name: z.string(),
  kind: z.enum(['int', 'float', 'enum', 'bool']),
  default: scalar,
  minimum: z.number().nullable(),
  maximum: z.number().nullable(),
  step: z.number().nullable(),
  choices: z.array(z.string()),
  odd: z.boolean(),
});
export type ParamInfo = z.infer<typeof paramSchema>;

export const operatorSchema = z.object({
  id: z.string(),
  kind: z.enum(['image', 'video']),
  group: z.string(),
  params: z.array(paramSchema),
});
export type OperatorInfo = z.infer<typeof operatorSchema>;

export const sampleSchema = z.object({
  id: z.string(),
  kind: z.enum(['image', 'video']),
  width: z.number(),
  height: z.number(),
  frames: z.number().nullable(),
  fps: z.number().nullable(),
  bytes: z.number(),
  sha256: z.string(),
  license: z.string(),
  source: z.string(),
  suggested: z.object({ operator: z.string(), parameters: z.record(z.string(), scalar) }),
  origin: z.enum(['synthetic', 'real']),
  author: z.string().nullable(),
  attribution: z.string().nullable(),
  licenseUrl: z.string().nullable(),
});
export type SampleInfo = z.infer<typeof sampleSchema>;

export const limitsSchema = z.object({
  imageBytes: z.number().int().positive(),
  videoBytes: z.number().int().positive(),
  imageSide: z.number().int().positive(),
  imagePixels: z.number().int().positive(),
  videoSide: z.number().int().positive(),
  videoSeconds: z.number().positive(),
  videoFrames: z.number().int().positive(),
  storedFrames: z.number().int().positive(),
  timingRepeats: z.number().int().positive(),
  experimentsPerSession: z.number().int().positive(),
  mode: z.enum(['local', 'demo']),
  retentionMinutes: z.number().int().nonnegative(),
});
export type Limits = z.infer<typeof limitsSchema>;

const status = z.enum(['queued', 'processing', 'completed', 'failed', 'cancelled']);
export type ExperimentStatus = z.infer<typeof status>;

export const experimentSchema = z.object({
  experimentId: z.string(),
  status,
  kind: z.enum(['image', 'video']),
  operator: z.string(),
  parameters: z.record(z.string(), scalar),
  createdAt: z.string(),
  completedAt: z.string().nullable(),
  input: z.object({
    source: z.enum(['sample', 'upload']),
    name: z.string(),
    sha256: z.string(),
    bytes: z.number(),
    kind: z.enum(['image', 'video']),
    width: z.number().nullable(),
    height: z.number().nullable(),
    channels: z.number().nullable(),
    dtype: z.string().nullable(),
    fps: z.number().nullable(),
    frames: z.number().nullable(),
    durationSeconds: z.number().nullable(),
  }),
  progress: z.object({ done: z.number(), total: z.number() }),
  result: z
    .object({
      measurements: z.record(z.string(), z.unknown()),
      timing: z.record(z.string(), z.unknown()),
      outputDigest: z.string().nullable(),
    })
    .nullable(),
  error: z.object({ code: z.string(), params: z.record(z.string(), z.unknown()) }).nullable(),
  frameCount: z.number(),
});
export type ExperimentView = z.infer<typeof experimentSchema>;

export const createdSchema = z.object({ experimentId: z.string(), status });

export const frameSchema = z.object({
  position: z.number(),
  index: z.number(),
  timeSeconds: z.number(),
  measurements: z.record(z.string(), z.unknown()),
});
export type FrameView = z.infer<typeof frameSchema>;

export const pixelSchema = z.object({
  x: z.number(),
  y: z.number(),
  gray: z.number(),
  neighbourhood: z.array(z.array(z.number().nullable())),
  bgr: z.tuple([z.number(), z.number(), z.number()]).optional(),
  rgb: z.tuple([z.number(), z.number(), z.number()]).optional(),
  hsv: z.tuple([z.number(), z.number(), z.number()]).optional(),
});
export type PixelInfo = z.infer<typeof pixelSchema>;

export const histogramSchema = z.object({
  bins: z.number(),
  total: z.number(),
  channels: z.record(z.string(), z.array(z.number())),
});
export type HistogramView = z.infer<typeof histogramSchema>;

export const suiteSchema = z.object({ id: z.string(), hasResult: z.boolean() });
export type SuiteInfo = z.infer<typeof suiteSchema>;

export const evaluationSchema = z.object({
  suite: z.string(),
  generatedAtUtc: z.string(),
  elapsedSeconds: z.number(),
  environment: z.record(z.string(), z.unknown()),
  tables: z.array(
    z.object({
      id: z.string(),
      columns: z.array(z.string()),
      rows: z.array(z.array(z.union([z.string(), z.number(), z.boolean(), z.null()]))),
    }),
  ),
  gallery: z.array(z.object({ id: z.string(), dataUri: z.string() })),
});
export type EvaluationView = z.infer<typeof evaluationSchema>;

export const errorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    params: z.record(z.string(), z.unknown()),
    correlationId: z.string(),
  }),
});

export type Layer = 'source' | 'output';

export interface RunRequest {
  readonly operator: string;
  readonly parameters: ParamValues;
  readonly repeats: number;
  readonly source: { kind: 'sample'; id: string } | { kind: 'file'; file: File };
  readonly reference?: File;
}
