import { PRACTICE } from '@/accounts';
import type { Account, Fetch } from '@/api';
import type { Services } from '@/session';
import type { KeyVault } from '@/signing';

type Answer = { status?: number; body?: unknown } | Error;
type Handler = (request: { path: string; body: unknown; token: string | null }) => Answer;

/** A pretend Mac. Routes are `METHOD /path`, and one that is missing fails the request. */
export class FakeMac {
  readonly requests: string[] = [];
  private readonly routes = new Map<string, Handler>();

  on(route: string, answer: Answer | Handler): this {
    this.routes.set(route, typeof answer === 'function' ? answer : () => answer);
    return this;
  }

  refuse(route: string, status: number, code: string, message = `refused: ${code}`): this {
    return this.on(route, { status, body: { error: { code, message, fields: [] } } });
  }

  count(route: string): number {
    return this.requests.filter((request) => request === route).length;
  }

  /** Routes are written without the practice account, which is the usual one. */
  readonly fetch: Fetch = async (url, { method, body, headers }) => {
    const { pathname, search } = new URL(url);
    const query = search.replace(`?account_id=${PRACTICE.id}`, '');
    const route = `${method} ${pathname}${query}`;
    this.requests.push(route);
    const answer = this.routes.get(route)?.({
      path: pathname,
      body: body === undefined ? undefined : JSON.parse(body),
      token: headers.Authorization ?? null,
    });
    if (answer === undefined || answer instanceof Error) throw answer ?? new Error('offline');
    const { status = 200, body: content } = answer;
    const text = content === undefined ? '' : JSON.stringify(content);
    return { status, ok: status < 400, text: async () => text };
  };
}

export const SAVED = {
  baseUrl: 'https://mac.example.ts.net',
  token: 'secret-token',
  deviceId: '11111111-1111-4111-8111-111111111111',
};

export function fakeVault() {
  return {
    isAvailable: jest.fn(() => true),
    create: jest.fn(async () => 'public-key'),
    sign: jest.fn(async (_message: Uint8Array, _prompt: string) => 'signature'),
    remove: jest.fn(async () => undefined),
  } satisfies KeyVault;
}

interface FakeOptions {
  isPaired?: boolean;
  /** The account that was on the screen when the app was closed. */
  opensWith?: Account | null;
}

export function fakeServices({ isPaired = true, opensWith = null }: FakeOptions = {}) {
  let saved: typeof SAVED | null = isPaired ? SAVED : null;
  const mac = new FakeMac();
  const vault = fakeVault();
  const connections = {
    load: jest.fn(async () => saved),
    save: jest.fn(async (connection: typeof SAVED) => {
      saved = connection;
    }),
    clear: jest.fn(async () => {
      saved = null;
    }),
  };
  let account = opensWith;
  const chosenAccount = {
    load: jest.fn(async () => account),
    save: jest.fn(async (next: Account) => {
      account = next;
    }),
    clear: jest.fn(async () => {
      account = null;
    }),
  };
  return { mac, vault, connections, chosenAccount, fetch: mac.fetch } satisfies Services & {
    mac: FakeMac;
  };
}
