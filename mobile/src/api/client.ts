import { z } from 'zod';

import * as schema from './schema.generated';
import { send, type ApiRequest, type Connection, type Fetch } from './transport';

/** Approving also sends the order to the paper broker, which can be slow. */
const APPROVE_TIMEOUT_MS = 30_000;

export type ApiClient = ReturnType<typeof createClient>;

/** One method for each route in docs/API.md. Decimals stay the strings the Mac sent. */
export function createClient(fetch: Fetch, connection: Connection) {
  const call = <T>(request: ApiRequest<T>) => send(fetch, connection, request);
  const ticketPath = (id: string) => `/v1/tickets/${encodeURIComponent(id)}`;

  const positionPath = (symbol: string) => `/v1/positions/${encodeURIComponent(symbol)}`;

  return {
    health: () => call({ method: 'GET', path: '/v1/health', response: schema.Health }),
    pair: (body: schema.PairingRequest) =>
      call({ method: 'POST', path: '/v1/pairing', body, response: schema.PairingResponse }),

    devices: () =>
      call({ method: 'GET', path: '/v1/devices', response: z.array(schema.DeviceView) }),
    revokeDevice: (id: string) =>
      call<void>({ method: 'DELETE', path: `/v1/devices/${encodeURIComponent(id)}` }),

    ticket: (id: string) =>
      call({ method: 'GET', path: ticketPath(id), response: schema.TicketView }),
    challengeTicket: (id: string) =>
      call({
        method: 'POST',
        path: `${ticketPath(id)}/challenge`,
        response: schema.OrderChallengeView,
      }),
    approveTicket: (id: string, body: schema.SignedAnswer) =>
      call({
        method: 'POST',
        path: `${ticketPath(id)}/approve`,
        body,
        response: schema.TicketView,
        timeoutMs: APPROVE_TIMEOUT_MS,
      }),
    skipTicket: (id: string) =>
      call({ method: 'POST', path: `${ticketPath(id)}/skip`, response: schema.TicketView }),

    killSwitch: () =>
      call({ method: 'GET', path: '/v1/kill-switch', response: schema.KillSwitchView }),
    turnKillSwitchOn: () =>
      call({ method: 'POST', path: '/v1/kill-switch/on', response: schema.KillSwitchView }),
    challengeKillSwitchOff: () =>
      call({
        method: 'POST',
        path: '/v1/kill-switch/off/challenge',
        response: schema.KillSwitchChallengeView,
      }),
    turnKillSwitchOff: (body: schema.SignedAnswer) =>
      call({ method: 'POST', path: '/v1/kill-switch/off', body, response: schema.KillSwitchView }),

    challengePositionClose: (symbol: string, price: string) =>
      call({
        method: 'POST',
        path: `${positionPath(symbol)}/close/challenge`,
        body: { price_per_share: price } satisfies schema.PositionProposal,
        response: schema.PositionChallengeView,
      }),
    closePosition: (symbol: string, price: string, answer: schema.SignedAnswer) =>
      call({
        method: 'POST',
        path: `${positionPath(symbol)}/close`,
        body: { price_per_share: price, answer } satisfies schema.PositionClose,
        response: schema.PositionChange,
      }),

    /** Only writes the order down. It still needs an approval, like any other order. */
    prepareSale: (symbol: string, quantity: number) =>
      call({
        method: 'POST',
        path: `${positionPath(symbol)}/sell`,
        body: { quantity } satisfies schema.SaleRequest,
        response: schema.SaleView,
      }),

    preferences: () =>
      call({ method: 'GET', path: '/v1/preferences', response: schema.PreferencesContentOutput }),
    challengePreferences: (preferences: schema.PreferencesContentOutput) =>
      call({
        method: 'POST',
        path: '/v1/preferences/challenge',
        body: { preferences } satisfies schema.PreferencesProposal,
        response: schema.PreferencesChallengeView,
      }),
    /** Needs an `answer` only when something allows more risk. */
    changePreferences: (
      preferences: schema.PreferencesContentOutput,
      answer: schema.SignedAnswer | null,
    ) =>
      call({
        method: 'PUT',
        path: '/v1/preferences',
        body: { preferences, answer } satisfies schema.PreferencesChange,
        response: schema.PreferencesContentOutput,
      }),

    today: () => call({ method: 'GET', path: '/v1/today', response: schema.TodayView }),
    latestRun: () => call({ method: 'GET', path: '/v1/runs/latest', response: schema.RunReport }),
    pitch: (id: string) =>
      call({
        method: 'GET',
        path: `/v1/pitches/${encodeURIComponent(id)}`,
        response: schema.PitchView,
      }),
    portfolio: () => call({ method: 'GET', path: '/v1/portfolio', response: schema.PortfolioView }),
    team: () => call({ method: 'GET', path: '/v1/team', response: schema.TeamView }),
    activity: (cursor: number | null) =>
      call({
        method: 'GET',
        path: cursor === null ? '/v1/activity' : `/v1/activity?cursor=${cursor}`,
        response: schema.ActivityPage,
      }),
    tradeCounts: () =>
      call({ method: 'GET', path: '/v1/trade-counts', response: schema.TradeCounts }),
  };
}
