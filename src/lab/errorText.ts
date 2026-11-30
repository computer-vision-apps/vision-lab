import { ApiError } from '../api/client';
import type { Translate } from '../content/types';

const KNOWN = new Set([
  'invalid_request', 'invalid_parameter', 'unknown_operator', 'unknown_sample', 'unsupported_media_type',
  'corrupt_media', 'unsupported_codec', 'payload_too_large', 'dimensions_too_large', 'duration_too_long',
  'resource_limit', 'not_found', 'authentication_required', 'idempotency_conflict', 'cancelled', 'processing_failed', 'forbidden_origin', 'missing_client_header',
  'model_missing', 'model_corrupt', 'internal_error', 'network', 'bad_response',
]);

type Has = (key: string) => boolean;
type Values = Record<string, string | number>;
const text = (value: unknown): string => (typeof value === 'string' || typeof value === 'number' ? String(value) : '');
const num = (value: unknown): number => (typeof value === 'number' ? value : 0);

function numericValues(params: Record<string, unknown>): Values {
  return {
    limit: num(params['limit']),
    width: num(params['width']),
    height: num(params['height']),
    seconds: num(params['seconds']),
    frames: num(params['frames']),
    needed: num(params['needed']),
  };
}

function wordValues(params: Record<string, unknown>, t: Translate, has: Has, operatorId?: string): Values {
  const whatKey = `errors.what.${text(params['what'])}`;
  const values: Values = {
    what: has(whatKey) ? t(whatKey) : '', field: text(params['field']), expected: text(params['expected']),
    model: text(params['model']),
  };
  const name = text(params['name']);
  const labelKey = `operators.${operatorId ?? ''}.params.${name}.label`;
  const reasonKey = `errors.reason.${text(params['reason'])}`;
  values['name'] = has(labelKey) ? t(labelKey) : name;
  values['reason'] = has(reasonKey) ? t(reasonKey) : '';
  return values;
}

/** Turn an API failure into a sentence from the content file. Never shows server prose, only coded messages. */
export function describeError(error: unknown, t: Translate, has: Has, operatorId?: string): string {
  const failure = error instanceof ApiError ? error : new ApiError('network');
  const code = KNOWN.has(failure.code) ? failure.code : 'internal_error';
  const values = { ...numericValues(failure.params), ...wordValues(failure.params, t, has, operatorId) };
  const reference = failure.correlationId ? ` ${t('errors.reference', { id: failure.correlationId })}` : '';
  return t(`errors.${code}`, values) + reference;
}
