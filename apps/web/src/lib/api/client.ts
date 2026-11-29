// fetch wrapper: same-origin cookie session, ApiError normalization, request time limits.
import i18n from 'i18next';
import type { ApiError } from '@contracts/types';

const env = import.meta.env;
const RAW_API_BASE = (env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');
/** Absolute API base. The default `/api/v1` is served by the Vite proxy in development (same origin, so the
 * httpOnly session cookie is sent automatically). */
export const API_BASE: string =
  RAW_API_BASE.startsWith('/') && typeof window !== 'undefined'
    ? `${window.location.origin}${RAW_API_BASE}`
    : RAW_API_BASE;

/** Normalized error thrown by every API call. */
export class ApiRequestError extends Error {
  status: number;
  code: string;
  details?: unknown;
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

// ---------------------------------------------------------------- execution

async function viaLive<T>(
  method: string,
  pathWithQuery: string,
  body: unknown,
  signal?: AbortSignal,
  raw?: boolean,
): Promise<T> {
  const headers: Record<string, string> = { Accept: raw ? '*/*' : 'application/json' };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined && body !== null) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  // Never hang on a slow API: our own timeout becomes a `timeout` ApiRequestError; the caller's abort still
  // propagates as AbortError.
  const ctrl = new AbortController();
  const limit = timeoutFor(method, pathWithQuery);
  const timer = setTimeout(() => ctrl.abort(), limit);
  const onAbort = () => ctrl.abort();
  signal?.addEventListener('abort', onAbort);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${pathWithQuery}`, {
      method,
      headers,
      body: payload,
      signal: ctrl.signal,
      credentials: 'include',
    });
  } catch (e) {
    if (ctrl.signal.aborted && !signal?.aborted) throw new ApiRequestError(0, 'timeout', `Timed out after ${limit} ms`);
    throw e;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', onAbort);
  }
  if (!res.ok) {
    let err: ApiError | undefined;
    try {
      err = (await res.json()) as ApiError;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiRequestError(
      res.status,
      err?.error?.code ?? `http_${res.status}`,
      err?.error?.message ?? res.statusText,
      err?.error?.details,
    );
  }
  if (raw) return (await res.blob()) as T;
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Per-request time limits: uploads and speech carry audio/images; speech runs a local model. */
function timeoutFor(method: string, path: string): number {
  if (/^\/(uploads|speech\/transcribe)/.test(path)) return 90_000;
  if (method === 'POST') return 25_000;
  return 12_000;
}

// ---------------------------------------------------------------- public API

export type Query = Record<string, string | number | boolean | null | undefined | string[]>;

export function buildQuery(q?: Query): string {
  if (!q) return '';
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) {
    if (v === undefined || v === null || v === '') continue;
    p.set(k, Array.isArray(v) ? v.join(',') : String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
  /** Return a Blob instead of parsed JSON. */
  raw?: boolean;
}

export async function request<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  opts: RequestOptions = {},
): Promise<T> {
  return viaLive<T>(method, `${path}${buildQuery(opts.query)}`, opts.body, opts.signal, opts.raw);
}

export const get = <T>(path: string, query?: Query, signal?: AbortSignal) =>
  request<T>('GET', path, { query, signal });
export const post = <T>(path: string, body?: unknown, query?: Query) =>
  request<T>('POST', path, { body: body ?? {}, query });

/** Human-readable message for any thrown error. */
/** HTTP status → friendly, translated message key (common:errors.*). P5: citizens never see raw server text. */
function friendlyKey(e: unknown): string | null {
  if (e instanceof ApiRequestError) {
    const s = e.status;
    if (s === 0 || e.code === 'network_error' || e.code === 'timeout') return 'network';
    if (s === 401) return 'unauthorized';
    if (s === 403) return 'forbidden';
    if (s === 404) return 'not_found';
    if (s === 409) return 'conflict';
    if (s === 413) return 'too_large';
    if (s === 429) return 'rate_limited';
    if (s === 400 || s === 422) return 'invalid';
    if (s >= 500) return 'server';
    return null;
  }
  if (e instanceof TypeError && /fetch|network|load failed/i.test(e.message)) return 'network';
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return 'network';
  return null;
}

export function errorMessage(e: unknown): string {
  const key = friendlyKey(e);
  if (key && i18n.isInitialized) {
    const text = i18n.t(`errors.${key}`, { ns: 'common', defaultValue: '' });
    if (text) return text;
  }
  if (e instanceof Error) return e.message;
  return String(e);
}

/**
 * Media URLs may be relative to the API host (`/api/v1/uploads/{id}`). Resolve them against the API origin.
 * Absolute, data: and blob: URLs pass through unchanged, so it is safe to apply more than once.
 */
export function mediaUrl(url: string | undefined | null): string {
  if (!url) return '';
  if (/^(https?:|data:|blob:)/i.test(url) || !url.startsWith('/')) return url;
  try {
    return new URL(url, new URL(API_BASE).origin).toString();
  } catch {
    return url;
  }
}
