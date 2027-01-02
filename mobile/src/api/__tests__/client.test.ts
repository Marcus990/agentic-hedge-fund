import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { createClient, type ApiClient } from '../client';
import { fakeFetch } from './fakes';

interface OpenApi {
  paths: Record<string, Record<string, unknown>>;
}

const DOCUMENT = JSON.parse(
  readFileSync(join(__dirname, '../../../../docs/openapi.json'), 'utf8'),
) as OpenApi;

const ID = '6f1c2b1e-8f0a-4c8e-9b57-0d5c1f2a3b4c';
const ANSWER = { nonce: 'n', signature: 's' };
const PREFERENCES = {
  horizon_years: 10,
  excluded_symbols: [],
  excluded_sectors: [],
  limits: {
    max_pick_sleeve: '0.1',
    max_position: '0.05',
    max_sector: '0.1',
    min_order_value: '400',
    warn_trades_per_week: 3,
    max_trades_per_week: 5,
    max_trades_per_year: 24,
    warn_sell_within_days: 90,
  },
};

const LIMITS = { largest_order: '500', largest_day: '1000' };

const CALLS: Record<keyof ApiClient, (client: ApiClient) => Promise<unknown>> = {
  health: (c) => c.health(),
  pair: (c) => c.pair({ code: 'ABCDE-FGHJK', device_name: 'Phone', public_key: 'k' }),
  devices: (c) => c.devices(),
  revokeDevice: (c) => c.revokeDevice(ID),
  accounts: (c) => c.accounts(),
  createPaperAccount: (c) => c.createPaperAccount('Bold ideas', '5000'),
  renameAccount: (c) => c.renameAccount(ID, 'FHSA'),
  moomooAccounts: (c) => c.moomooAccounts(),
  connectMoomooAccount: (c) => c.connectMoomooAccount('TFSA', '6543'),
  ticket: (c) => c.ticket(ID),
  challengeTicket: (c) => c.challengeTicket(ID),
  approveTicket: (c) => c.approveTicket(ID, ANSWER),
  skipTicket: (c) => c.skipTicket(ID),
  latestRun: (c) => c.latestRun(),
  teamActivity: (c) => c.teamActivity(),
  killSwitch: (c) => c.killSwitch(),
  turnKillSwitchOn: (c) => c.turnKillSwitchOn(),
  challengeKillSwitchOff: (c) => c.challengeKillSwitchOff(),
  turnKillSwitchOff: (c) => c.turnKillSwitchOff(ANSWER),
  liveTrading: (c) => c.liveTrading(ID),
  challengeLiveTradingOn: (c) => c.challengeLiveTradingOn(ID, LIMITS),
  turnLiveTradingOn: (c) => c.turnLiveTradingOn(ID, LIMITS, ANSWER),
  turnLiveTradingOff: (c) => c.turnLiveTradingOff(ID),
  challengePositionClose: (c) => c.challengePositionClose(ID, 'ACME', '0'),
  closePosition: (c) => c.closePosition(ID, 'ACME', '0', ANSWER),
  prepareSale: (c) => c.prepareSale(ID, 'ACME', 4),
  preferences: (c) => c.preferences(),
  models: (c) => c.models(),
  chooseModel: (c) => c.chooseModel({ agent: 'street', model: null }),
  influence: (c) => c.influence(),
  changeInfluence: (c) =>
    c.changeInfluence({ agents: [{ name: 'catalyst', level: 'low' }], sources: [] }),
  challengePreferences: (c) => c.challengePreferences(PREFERENCES),
  changePreferences: (c) => c.changePreferences(PREFERENCES, null),
  today: (c) => c.today(ID),
  pitch: (c) => c.pitch(ID, ID),
  portfolio: (c) => c.portfolio(ID),
  team: (c) => c.team(ID),
  activity: (c) => c.activity(null),
  tradeCounts: (c) => c.tradeCounts(ID),
};

async function routeOf(run: (client: ApiClient) => Promise<unknown>): Promise<string> {
  const { fetch, requests } = fakeFetch(200, {});
  await run(createClient(fetch, { baseUrl: '', token: 't' })).catch(() => undefined);
  const { method, url } = requests[0]!;
  const path = Object.keys(DOCUMENT.paths).find((template) =>
    new RegExp(`^${template.replace(/\{[^}]+\}/g, '[^/]+')}$`).test(url.split('?')[0]!),
  );
  return `${method} ${path}`;
}

test('covers every documented route exactly once', async () => {
  const documented = Object.entries(DOCUMENT.paths).flatMap(([path, operations]) =>
    Object.keys(operations).map((method) => `${method.toUpperCase()} ${path}`),
  );
  const used = await Promise.all(Object.values(CALLS).map(routeOf));
  expect(used.sort()).toEqual(documented.sort());
});

test('ids cannot change the path', async () => {
  const { fetch, requests } = fakeFetch(200, {});
  const client = createClient(fetch, { baseUrl: '', token: 't' });
  await client.ticket('../kill-switch/on?x=').catch(() => undefined);
  expect(requests[0]?.url).toBe('/v1/tickets/..%2Fkill-switch%2Fon%3Fx%3D');
});

test('passes the cursor on for older activity', async () => {
  const { fetch, requests } = fakeFetch(200, { items: [], next_cursor: null });
  await createClient(fetch, { baseUrl: '', token: 't' }).activity(17);
  expect(requests[0]?.url).toBe('/v1/activity?cursor=17');
});

test('refuses preferences with a missing limit', async () => {
  const { max_position: _, ...limits } = PREFERENCES.limits;
  const { fetch } = fakeFetch(200, { ...PREFERENCES, limits });
  await expect(
    createClient(fetch, { baseUrl: '', token: 't' }).preferences(),
  ).rejects.toMatchObject({ kind: 'invalid_response' });
});
