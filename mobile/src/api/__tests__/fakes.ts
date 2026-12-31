import type { Fetch } from '../transport';

type Init = Parameters<Fetch>[1];

export interface SentRequest extends Init {
  url: string;
}

/** A server that gives every request the same answer and remembers what it was asked. */
export function fakeFetch(status: number, body: unknown) {
  const requests: SentRequest[] = [];
  const text = typeof body === 'string' ? body : JSON.stringify(body);
  const fetch: Fetch = async (url, init) => {
    requests.push({ url, ...init });
    return { ok: status >= 200 && status < 300, status, text: async () => text };
  };
  return { fetch, requests };
}
