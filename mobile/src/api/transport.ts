import type { ZodType } from 'zod';

import { ApiError } from './errors';
import { ErrorResponse } from './schema.generated';

const DEFAULT_TIMEOUT_MS = 10_000;

/** The part of `fetch` that is used, so tests can pass a small fake. */
export type Fetch = (
  url: string,
  init: {
    method: string;
    headers: Record<string, string>;
    body?: string;
    signal: AbortSignal;
    credentials: 'omit';
    redirect: 'error';
  },
) => Promise<{ ok: boolean; status: number; text: () => Promise<string> }>;

export interface Connection {
  baseUrl: string;
  token: string | null;
  /** Called when the Mac no longer accepts the token, whichever request finds out. */
  onPairingLost?: () => void;
}

export interface ApiRequest<T> {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  path: string;
  /** Left out when the answer has no body. */
  response?: ZodType<T>;
  body?: unknown;
  timeoutMs?: number;
}

/**
 * Sends one request and checks the answer. It never retries, because only the
 * caller knows whether repeating a request is safe.
 */
export async function send<T>(
  fetch: Fetch,
  { baseUrl, token, onPairingLost }: Connection,
  request: ApiRequest<T>,
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'Cache-Control': 'no-store',
  };
  if (token !== null) headers.Authorization = `Bearer ${token}`;
  if (request.body !== undefined) headers['Content-Type'] = 'application/json';

  const { status, ok, text } = await withTimeout(
    request.timeoutMs ?? DEFAULT_TIMEOUT_MS,
    async (signal) => {
      const response = await fetch(`${baseUrl}${request.path}`, {
        method: request.method,
        headers,
        ...(request.body !== undefined && { body: JSON.stringify(request.body) }),
        signal,
        // Cookies are never needed, and a redirect could carry the token elsewhere.
        credentials: 'omit',
        redirect: 'error',
      });
      return { status: response.status, ok: response.ok, text: await response.text() };
    },
  );
  if (!ok) {
    const error = refusal(status, text);
    if (error.needsPairing) onPairingLost?.();
    throw error;
  }
  if (request.response === undefined) return undefined as T;
  const parsed = request.response.safeParse(parseJson(text));
  if (!parsed.success) {
    throw new ApiError(
      'invalid_response',
      'Your Mac sent something this app does not understand. The app may need an update.',
      null,
      status,
    );
  }
  return parsed.data;
}

async function withTimeout<R>(
  timeoutMs: number,
  run: (signal: AbortSignal) => Promise<R>,
): Promise<R> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await run(controller.signal);
  } catch {
    // The original error is dropped on purpose: it can contain the address.
    if (controller.signal.aborted) {
      throw new ApiError('timeout', 'Your Mac took too long to answer.');
    }
    throw new ApiError(
      'unreachable',
      'Your Mac cannot be reached. Check that it is awake and that Tailscale is connected.',
    );
  } finally {
    clearTimeout(timer);
  }
}

function refusal(status: number, text: string): ApiError {
  const parsed = ErrorResponse.safeParse(parseJson(text));
  if (parsed.success) {
    const { code, message } = parsed.data.error;
    return new ApiError('refused', message, code, status);
  }
  // For example the private proxy, when the service behind it is not running.
  return new ApiError(
    'unreachable',
    'Your Mac was reached, but the service behind the app did not answer. Check that it is running.',
    null,
    status,
  );
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}
