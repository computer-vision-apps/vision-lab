import { z } from 'zod';
import {
  createdSchema,
  errorEnvelopeSchema,
  evaluationSchema,
  experimentSchema,
  frameSchema,
  histogramSchema,
  limitsSchema,
  operatorSchema,
  pixelSchema,
  sampleSchema,
  suiteSchema,
  type EvaluationView,
  type ExperimentView,
  type FrameView,
  type HistogramView,
  type Layer,
  type Limits,
  type OperatorInfo,
  type PixelInfo,
  type RunRequest,
  type SampleInfo,
  type SuiteInfo,
} from './schemas';

/** A failure with a stable code the interface turns into text. `network` and `bad_response` are client-side. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly params: Record<string, unknown> = {},
    readonly status = 0,
    readonly correlationId?: string,
  ) {
    super(code);
  }
}

export interface PixelQuery {
  readonly x: number;
  readonly y: number;
  readonly layer: Layer;
  readonly frame?: number;
}

export interface ApiClient {
  limits(this: void, signal?: AbortSignal): Promise<Limits>;
  operators(this: void, signal?: AbortSignal): Promise<OperatorInfo[]>;
  samples(this: void, signal?: AbortSignal): Promise<SampleInfo[]>;
  createExperiment(request: RunRequest, signal?: AbortSignal): Promise<{ experimentId: string }>;
  experiment(id: string, signal?: AbortSignal): Promise<ExperimentView>;
  experiments(signal?: AbortSignal): Promise<ExperimentView[]>;
  cancel(id: string): Promise<ExperimentView>;
  remove(id: string): Promise<void>;
  pixel(id: string, query: PixelQuery, signal?: AbortSignal): Promise<PixelInfo>;
  histogram(id: string, layer: Layer, frame?: number, signal?: AbortSignal): Promise<HistogramView>;
  frames(id: string, signal?: AbortSignal): Promise<FrameView[]>;
  suites(signal?: AbortSignal): Promise<SuiteInfo[]>;
  runSuite(id: string, signal?: AbortSignal): Promise<EvaluationView>;
  suiteExportUrl(id: string): string;
  pictureUrl(id: string, layer: Layer, frame?: number): string;
  samplePreviewUrl(sampleId: string): string;
  manifestUrl(id: string): string;
}

const CLIENT_HEADER = { 'X-Vision-Lab-Client': 'web' };

/** True for a cancelled fetch. Checked by name: DOMException is not always an `Error` subclass across realms. */
export function isAbort(error: unknown): boolean {
  return typeof error === 'object' && error !== null && (error as { name?: unknown }).name === 'AbortError';
}
const enc = encodeURIComponent;
const frameQuery = (frame?: number): string => (frame === undefined ? '' : `&frame=${frame}`);

async function failureFrom(response: Response): Promise<ApiError> {
  try {
    const { code, params, correlationId } = errorEnvelopeSchema.parse(await response.json()).error;
    return new ApiError(code, params, response.status, correlationId);
  } catch {
    return new ApiError('internal_error', {}, response.status);
  }
}

function makeTransport(fetchImpl: typeof fetch) {
  async function send(path: string, init: RequestInit = {}): Promise<Response> {
    let response: Response;
    try {
      response = await fetchImpl(path, {
        credentials: 'same-origin',
        ...init,
        headers: { ...CLIENT_HEADER, ...init.headers },
      });
    } catch (error) {
      if (isAbort(error)) throw error;
      throw new ApiError('network');
    }
    if (!response.ok) throw await failureFrom(response);
    return response;
  }

  async function parse<S extends z.ZodType>(response: Response, schema: S): Promise<z.infer<S>> {
    try {
      return schema.parse(await response.json());
    } catch {
      throw new ApiError('bad_response', {}, response.status);
    }
  }

  const getJson = async <S extends z.ZodType>(
    path: string, schema: S, signal?: AbortSignal, cache?: RequestCache,
  ): Promise<z.infer<S>> => parse(await send(path, { signal, cache }), schema);

  return { send, parse, getJson };
}

function creationForm(request: RunRequest): FormData {
  const { operator, parameters, repeats, source } = request;
  const form = new FormData();
  const body = { operator, parameters, repeats, ...(source.kind === 'sample' ? { sampleId: source.id } : {}) };
  form.append('request', JSON.stringify(body));
  if (source.kind === 'file') form.append('file', source.file);
  if (request.reference) form.append('reference', request.reference);
  return form;
}

export function createApiClient(fetchImpl: typeof fetch = (...args) => fetch(...args)): ApiClient {
  const { send, parse, getJson } = makeTransport(fetchImpl);
  const experimentPath = (id: string): string => `/api/v1/experiments/${enc(id)}`;
  return {
    limits: (signal) => getJson('/api/v1/limits', limitsSchema, signal, 'no-store'),
    operators: (signal) => getJson('/api/v1/operators', z.array(operatorSchema), signal),
    samples: (signal) => getJson('/api/v1/samples', z.array(sampleSchema), signal),
    createExperiment: async (request, signal) =>
      parse(await send('/api/v1/experiments', { method: 'POST', body: creationForm(request), signal }), createdSchema),
    experiment: (id, signal) => getJson(experimentPath(id), experimentSchema, signal),
    experiments: (signal) => getJson('/api/v1/experiments', z.array(experimentSchema), signal),
    cancel: async (id) => parse(await send(`${experimentPath(id)}/cancel`, { method: 'POST' }), experimentSchema),
    remove: async (id) => {
      await send(experimentPath(id), { method: 'DELETE' });
    },
    pixel: (id, { x, y, layer, frame }, signal) =>
      getJson(`${experimentPath(id)}/pixel?x=${x}&y=${y}&layer=${layer}${frameQuery(frame)}`, pixelSchema, signal),
    histogram: (id, layer, frame, signal) =>
      getJson(`${experimentPath(id)}/histogram?layer=${layer}${frameQuery(frame)}`, histogramSchema, signal),
    frames: (id, signal) => getJson(`${experimentPath(id)}/frames`, z.array(frameSchema), signal),
    suites: (signal) => getJson('/api/v1/analysis/suites', z.array(suiteSchema), signal),
    runSuite: async (id, signal) =>
      parse(await send(`/api/v1/analysis/suites/${enc(id)}/run`, { method: 'POST', signal }), evaluationSchema),
    suiteExportUrl: (id) => `/api/v1/analysis/suites/${enc(id)}/export`,
    pictureUrl: (id, layer, frame) => `${experimentPath(id)}/${layer}${frame === undefined ? '' : `?frame=${frame}`}`,
    samplePreviewUrl: (sampleId) => `/api/v1/samples/${enc(sampleId)}/preview`,
    manifestUrl: (id) => `${experimentPath(id)}/manifest`,
  };
}
