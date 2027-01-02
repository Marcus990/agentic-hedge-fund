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

  /** Every account-bound route names its account. The Mac has no default. */
  const inAccount = (path: string, accountId: string) =>
    `${path}?account_id=${encodeURIComponent(accountId)}`;
  const liveTradingPath = (accountId: string) =>
    `/v1/accounts/${encodeURIComponent(accountId)}/live-trading`;
  const positionPath = (symbol: string, action: string, accountId: string) =>
    inAccount(`/v1/positions/${encodeURIComponent(symbol)}/${action}`, accountId);

  return {
    health: () => call({ method: 'GET', path: '/v1/health', response: schema.Health }),
    pair: (body: schema.PairingRequest) =>
      call({ method: 'POST', path: '/v1/pairing', body, response: schema.PairingResponse }),

    devices: () =>
      call({ method: 'GET', path: '/v1/devices', response: z.array(schema.DeviceView) }),
    revokeDevice: (id: string) =>
      call<void>({ method: 'DELETE', path: `/v1/devices/${encodeURIComponent(id)}` }),

    accounts: () =>
      call({ method: 'GET', path: '/v1/accounts', response: z.array(schema.Account) }),
    createPaperAccount: (name: string, startingCash: string) =>
      call({
        method: 'POST',
        path: '/v1/accounts',
        body: { name, starting_cash: startingCash } satisfies schema.PaperAccountRequest,
        response: schema.Account,
      }),

    renameAccount: (id: string, name: string) =>
      call({
        method: 'PATCH',
        path: `/v1/accounts/${encodeURIComponent(id)}`,
        body: { name } satisfies schema.AccountNameRequest,
        response: schema.Account,
      }),

    moomooAccounts: () =>
      call({
        method: 'GET',
        path: '/v1/accounts/moomoo',
        response: z.array(schema.BrokerAccountView),
      }),
    connectMoomooAccount: (name: string, ending: string) =>
      call({
        method: 'POST',
        path: '/v1/accounts/moomoo',
        body: { name, ending } satisfies schema.LiveAccountRequest,
        response: schema.Account,
      }),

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

    liveTrading: (accountId: string) =>
      call({
        method: 'GET',
        path: liveTradingPath(accountId),
        response: schema.LiveTradingView,
      }),
    challengeLiveTradingOn: (accountId: string, limits: schema.LiveLimitsOutput) =>
      call({
        method: 'POST',
        path: `${liveTradingPath(accountId)}/on/challenge`,
        body: { limits } satisfies schema.LiveTradingRequest,
        response: schema.LiveTradingChallengeView,
      }),
    turnLiveTradingOn: (
      accountId: string,
      limits: schema.LiveLimitsOutput,
      answer: schema.SignedAnswer,
    ) =>
      call({
        method: 'POST',
        path: `${liveTradingPath(accountId)}/on`,
        body: { limits, answer } satisfies schema.LiveTradingStart,
        response: schema.LiveTradingView,
      }),
    turnLiveTradingOff: (accountId: string) =>
      call({
        method: 'POST',
        path: `${liveTradingPath(accountId)}/off`,
        response: schema.LiveTradingView,
      }),

    challengePositionClose: (accountId: string, symbol: string, price: string) =>
      call({
        method: 'POST',
        path: positionPath(symbol, 'close/challenge', accountId),
        body: { price_per_share: price } satisfies schema.PositionProposal,
        response: schema.PositionChallengeView,
      }),
    closePosition: (
      accountId: string,
      symbol: string,
      price: string,
      answer: schema.SignedAnswer,
    ) =>
      call({
        method: 'POST',
        path: positionPath(symbol, 'close', accountId),
        body: { price_per_share: price, answer } satisfies schema.PositionClose,
        response: schema.PositionChange,
      }),

    /** Only writes the order down. It still needs an approval, like any other order. */
    prepareSale: (accountId: string, symbol: string, quantity: number) =>
      call({
        method: 'POST',
        path: positionPath(symbol, 'sell', accountId),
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

    models: () => call({ method: 'GET', path: '/v1/models', response: schema.ModelsView }),
    chooseModel: (body: schema.ModelChoice) =>
      call({ method: 'PUT', path: '/v1/models', body, response: schema.ModelsView }),

    influence: () => call({ method: 'GET', path: '/v1/influence', response: schema.InfluenceView }),
    changeInfluence: (levels: schema.InfluenceChange) =>
      call({
        method: 'PUT',
        path: '/v1/influence',
        body: levels,
        response: schema.InfluenceView,
      }),

    today: (accountId: string) =>
      call({ method: 'GET', path: inAccount('/v1/today', accountId), response: schema.TodayView }),
    latestRun: () => call({ method: 'GET', path: '/v1/runs/latest', response: schema.RunReport }),
    teamActivity: () =>
      call({
        method: 'GET',
        path: '/v1/runs/latest/activity',
        response: schema.TeamActivity,
      }),
    pitch: (accountId: string, id: string) =>
      call({
        method: 'GET',
        path: inAccount(`/v1/pitches/${encodeURIComponent(id)}`, accountId),
        response: schema.PitchView,
      }),
    portfolio: (accountId: string) =>
      call({
        method: 'GET',
        path: inAccount('/v1/portfolio', accountId),
        response: schema.PortfolioView,
      }),
    team: (accountId: string) =>
      call({ method: 'GET', path: inAccount('/v1/team', accountId), response: schema.TeamView }),
    activity: (cursor: number | null) =>
      call({
        method: 'GET',
        path: cursor === null ? '/v1/activity' : `/v1/activity?cursor=${cursor}`,
        response: schema.ActivityPage,
      }),
    tradeCounts: (accountId: string) =>
      call({
        method: 'GET',
        path: inAccount('/v1/trade-counts', accountId),
        response: schema.TradeCounts,
      }),
  };
}
