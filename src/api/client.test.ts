import { describe, expect, it, vi } from 'vitest';
import { ApiError, createApiClient } from './client';

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

function client(response: Response | Error | DOMException) {
  const fetchImpl = vi.fn<typeof fetch>(() =>
    response instanceof Response ? Promise.resolve(response) : Promise.reject(response),
  );
  return { api: createApiClient(fetchImpl), fetchImpl };
}

function field(form: FormData, name: string): string {
  const value = form.get(name);
  if (typeof value !== 'string') throw new Error(`form field ${name} is not text`);
  return value;
}

const limits = {
  imageBytes: 1, videoBytes: 1, imageSide: 1, imagePixels: 1, videoSide: 1, videoSeconds: 1, videoFrames: 1,
  storedFrames: 1, timingRepeats: 1, experimentsPerSession: 1, mode: 'local', retentionMinutes: 30,
};

describe('createApiClient', () => {
  it('[SEC-02] sends the client header, keeps cookies same-origin and validates the response', async () => {
    const { api, fetchImpl } = client(json(limits));
    await expect(api.limits()).resolves.toEqual(limits);
    const [url, init] = fetchImpl.mock.calls[0] ?? [];
    expect(url).toBe('/api/v1/limits');
    expect(init?.credentials).toBe('same-origin');
    expect(init?.headers).toMatchObject({ 'X-Vision-Lab-Client': 'web' });
  });

  it('[SEC-11] turns an error envelope into an ApiError with code, params and correlation id', async () => {
    const { api } = client(json({ error: { code: 'not_found', params: { a: 1 }, correlationId: 'cid-1' } }, 404));
    const error = await api.experiment('x').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: 'not_found', params: { a: 1 }, status: 404, correlationId: 'cid-1' });
  });

  it('[SEC-11] never trusts an error body it cannot parse', async () => {
    const { api } = client(new Response('<html>proxy error</html>', { status: 502 }));
    await expect(api.samples()).rejects.toMatchObject({ code: 'internal_error', status: 502 });
  });

  it('[SEC-11] reports a malformed success body as bad_response instead of passing it on', async () => {
    const { api } = client(json({ unexpected: true }));
    await expect(api.limits()).rejects.toMatchObject({ code: 'bad_response' });
    const { api: textApi } = client(new Response('not json', { status: 200 }));
    await expect(textApi.operators()).rejects.toMatchObject({ code: 'bad_response' });
  });

  it('[SEC-11] maps a failed connection to `network` but lets aborts through untouched', async () => {
    await expect(client(new TypeError('Failed to fetch')).api.samples()).rejects.toMatchObject({ code: 'network' });
    const abort = new DOMException('stop', 'AbortError');
    await expect(client(abort).api.samples()).rejects.toBe(abort);
  });

  it('posts experiments as multipart with the JSON request and the file', async () => {
    const { api, fetchImpl } = client(json({ experimentId: 'abc', status: 'queued' }, 202));
    const file = new File(['x'], 'a.png');
    await expect(api.createExperiment({ operator: 'sobel', parameters: { ksize: 3 }, repeats: 2, source: { kind: 'file', file } })).resolves.toEqual({ experimentId: 'abc', status: 'queued' });
    const init = fetchImpl.mock.calls[0]?.[1];
    expect(init?.method).toBe('POST');
    const form = init?.body as FormData;
    expect(JSON.parse(field(form, 'request'))).toEqual({ operator: 'sobel', parameters: { ksize: 3 }, repeats: 2 });
    expect(form.get('file')).toBeInstanceOf(File);
    const sample = client(json({ experimentId: 'b', status: 'queued' }, 202));
    await sample.api.createExperiment({ operator: 'identity', parameters: {}, repeats: 1, source: { kind: 'sample', id: 'shapes' } });
    const body = sample.fetchImpl.mock.calls[0]?.[1]?.body as FormData;
    expect(JSON.parse(field(body, 'request'))).toMatchObject({ sampleId: 'shapes' });
    expect(body.get('file')).toBeNull();
  });

  it('builds encoded URLs and uses the right verbs', async () => {
    const { api, fetchImpl } = client(new Response(null, { status: 204 }));
    await api.remove('a/b');
    expect(fetchImpl.mock.calls[0]?.[0]).toBe('/api/v1/experiments/a%2Fb');
    expect(fetchImpl.mock.calls[0]?.[1]?.method).toBe('DELETE');
    expect(api.pictureUrl('id', 'output')).toBe('/api/v1/experiments/id/output');
    expect(api.pictureUrl('id', 'source', 3)).toBe('/api/v1/experiments/id/source?frame=3');
    expect(api.samplePreviewUrl('moving blob')).toBe('/api/v1/samples/moving%20blob/preview');
    expect(api.manifestUrl('id')).toBe('/api/v1/experiments/id/manifest');
    expect(api.suiteExportUrl('edges')).toBe('/api/v1/analysis/suites/edges/export');
  });

  it('queries pixels, histograms, frames and suites at the documented paths', async () => {
    const paths: string[] = [];
    const bodies: Record<string, unknown> = { // checked in this order: "/run" must win over "/suites"
      pixel: { x: 1, y: 2, gray: 3, neighbourhood: [[1]] },
      histogram: { bins: 256, total: 1, channels: { gray: [1] } },
      frames: [],
      run: { suite: 'edges', generatedAtUtc: 'x', elapsedSeconds: 1, environment: {}, tables: [], gallery: [] },
      suites: [{ id: 'edges', hasResult: false }],
      cancel: null,
    };
    const fetchImpl = vi.fn((url: string) => {
      paths.push(url);
      const key = Object.keys(bodies).find((k) => url.includes(k)) ?? 'cancel';
      return Promise.resolve(json(bodies[key]));
    });
    const api = createApiClient(fetchImpl as unknown as typeof fetch);
    await api.pixel('e', { x: 1, y: 2, layer: 'source', frame: 4 });
    await api.histogram('e', 'output');
    await api.frames('e');
    await api.suites();
    await api.runSuite('edges');
    expect(paths).toEqual([
      '/api/v1/experiments/e/pixel?x=1&y=2&layer=source&frame=4',
      '/api/v1/experiments/e/histogram?layer=output',
      '/api/v1/experiments/e/frames',
      '/api/v1/analysis/suites',
      '/api/v1/analysis/suites/edges/run',
    ]);
    await expect(api.cancel('e')).rejects.toMatchObject({ code: 'bad_response' });
  });
});
