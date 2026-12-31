import { z } from 'zod';

import { ApiError } from '../errors';
import { send, type ApiRequest, type Fetch } from '../transport';
import { fakeFetch } from './fakes';

const CONNECTION = { baseUrl: 'https://mac.example.ts.net', token: 'secret-token' };
const REQUEST = {
  method: 'GET',
  path: '/v1/health',
  response: z.object({ price: z.string() }),
} satisfies ApiRequest<{ price: string }>;

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => null,
    (reason: unknown) => reason,
  );
  if (!(error instanceof ApiError)) throw new Error('expected an ApiError');
  return error;
}

test('returns checked data with decimals still as text', async () => {
  const { fetch, requests } = fakeFetch(200, { price: '42.10', extra: 1 });
  expect(await send(fetch, CONNECTION, REQUEST)).toEqual({ price: '42.10' });
  expect(requests[0]).toMatchObject({
    url: 'https://mac.example.ts.net/v1/health',
    credentials: 'omit',
    redirect: 'error',
    headers: { Authorization: 'Bearer secret-token', 'Cache-Control': 'no-store' },
  });
  expect(requests[0]).not.toHaveProperty('body');
});

test('sends no token before pairing', async () => {
  const { fetch, requests } = fakeFetch(200, { price: '1' });
  await send(fetch, { ...CONNECTION, token: null }, REQUEST);
  expect(requests[0]?.headers).not.toHaveProperty('Authorization');
});

test('keeps the code and message of a refusal', async () => {
  const { fetch } = fakeFetch(409, {
    error: { code: 'kill_switch_on', message: 'The kill switch is on.', fields: [] },
  });
  const error = await failure(send(fetch, CONNECTION, REQUEST));
  expect(error).toMatchObject({ kind: 'refused', status: 409, message: 'The kill switch is on.' });
  expect(error.is('kill_switch_on')).toBe(true);
  expect(error.outcomeIsUnknown).toBe(false);
});

test.each([
  ['unauthorized', 401],
  ['device_revoked', 403],
])('%s means pairing again', async (code, status) => {
  const { fetch } = fakeFetch(status, { error: { code, message: 'x', fields: [] } });
  const onPairingLost = jest.fn();
  const error = await failure(send(fetch, { ...CONNECTION, onPairingLost }, REQUEST));
  expect(error.needsPairing).toBe(true);
  expect(onPairingLost).toHaveBeenCalledTimes(1);
});

test.each([
  [
    'a server error',
    500,
    { error: { code: 'internal_error', message: 'x', fields: [] } },
    'refused',
  ],
  ['a proxy error page', 502, '<html>Bad gateway</html>', 'unreachable'],
  ['a float where text is due', 200, { price: 42.1 }, 'invalid_response'],
  ['an empty body', 200, '', 'invalid_response'],
])('%s leaves the outcome unknown', async (_, status, body, kind) => {
  const { fetch } = fakeFetch(status, body);
  const error = await failure(send(fetch, CONNECTION, REQUEST));
  expect(error.kind).toBe(kind);
  expect(error.outcomeIsUnknown).toBe(true);
});

test('hides the cause of a network failure, which may name the address', async () => {
  const fetch: Fetch = async () => {
    throw new Error('could not connect to https://mac.example.ts.net with secret-token');
  };
  const error = await failure(send(fetch, CONNECTION, REQUEST));
  expect(error.kind).toBe('unreachable');
  expect(`${error.message} ${error.stack}`).not.toMatch(/mac\.example|secret-token/);
});

describe('timeouts', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  const untilAborted = (signal: AbortSignal) =>
    new Promise<never>((_, reject) => {
      signal.addEventListener('abort', () => reject(new Error('aborted')));
    });

  test.each<[string, Fetch]>([
    ['no answer', (_, { signal }) => untilAborted(signal)],
    [
      'a body that never ends',
      async (_, { signal }) => ({ ok: true, status: 200, text: () => untilAborted(signal) }),
    ],
  ])('stops waiting for %s', async (_, fetch) => {
    const result = failure(send(fetch, CONNECTION, { ...REQUEST, timeoutMs: 500 }));
    await jest.advanceTimersByTimeAsync(500);
    const error = await result;
    expect(error.kind).toBe('timeout');
    expect(error.outcomeIsUnknown).toBe(true);
  });
});
