import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { PRACTICE } from '@/accounts';
import type { Account, LiveTradingView } from '@/api';
import { contentDigest } from '@/signing/digest';
import { fakeServices } from '@/testing/fake-services';
import { NONCE, portfolio, today } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const REAL: Account = {
  id: '33333333-3333-4333-8333-333333333333',
  name: 'TFSA',
  mode: 'live',
  created_at: '2026-01-05T14:00:00Z',
};
const PATH = `/v1/accounts/${REAL.id}/live-trading`;
const LIMITS = { largest_order: '500', largest_day: '1000' };
const OFF: LiveTradingView = { limits: null, changed_at: null, allowed_by_broker: true };
const ON: LiveTradingView = { ...OFF, limits: LIMITS, changed_at: '2026-01-05T14:00:00Z' };

const press = async (name: string | RegExp) =>
  userEvent.press(await screen.findByRole('button', { name }));

function challenge(limits = LIMITS) {
  const change = { account_id: REAL.id, after_change: 0, limits };
  return {
    purpose: 'live-trading-on',
    nonce: NONCE,
    subject: REAL.id,
    digest: contentDigest(change),
    decision: 'turn-on',
    expires_at: '2026-01-05T14:02:00Z',
    change,
  };
}

async function openSettings(account: Account, view: LiveTradingView = OFF) {
  mockServices = fakeServices();
  const query = account.mode === 'live' ? `?account_id=${REAL.id}` : '';
  mockServices.mac
    .on('GET /v1/accounts', { body: [PRACTICE, REAL] })
    .on('GET /v1/accounts/moomoo', { body: [] })
    .on('GET /v1/today', { body: today })
    .on('GET /v1/portfolio', { body: portfolio })
    .on(`GET /v1/today${query}`, { body: today })
    .on(`GET /v1/portfolio${query}`, { body: portfolio })
    .on(`GET ${PATH}`, { body: view })
    .on(`POST ${PATH}/on/challenge`, { body: challenge() });
  await renderRouter('./src/app', { initialUrl: '/accounts' });
  await press(new RegExp(`^${account.name}`));
  await press('Settings');
}

async function enterLimits(order = '500', day = '1000') {
  await press('Turn on real orders…');
  await userEvent.type(screen.getByLabelText('Most in one order, in US dollars'), order);
  await userEvent.type(screen.getByLabelText('Most in one day, in US dollars'), day);
  await press('Continue');
}

test('a practice account has no real orders to turn on', async () => {
  await openSettings(PRACTICE);
  expect(await screen.findByText('Kill switch')).toBeOnTheScreen();
  expect(screen.queryByText(/^Real orders in/)).toBeNull();
});

test('turns on only after the limits and Face ID', async () => {
  await openSettings(REAL);
  expect(await screen.findByText('They are off')).toBeOnTheScreen();
  const { mac, vault } = mockServices;
  let sent: unknown;
  mac.on(`POST ${PATH}/on`, ({ body }) => {
    sent = body;
    mac.on(`GET ${PATH}`, { body: ON });
    return { body: ON };
  });
  await enterLimits();
  expect(await screen.findByText('Allow orders with real money?')).toBeOnTheScreen();
  expect(vault.sign).not.toHaveBeenCalled();
  await press('Turn on with Face ID');
  expect(await screen.findByText('They are on')).toBeOnTheScreen();
  expect(screen.getByText('US$1,000.00')).toBeOnTheScreen();
  expect(vault.sign).toHaveBeenCalledTimes(1);
  expect(sent).toEqual({ limits: LIMITS, answer: { nonce: NONCE, signature: 'signature' } });
});

test.each([
  ['', '1000', /Enter two amounts/],
  ['0', '1000', /Enter two amounts/],
  ['500', '400', /cannot be below/],
])('does not ask the Mac for "%s" and "%s"', async (order, day, message) => {
  await openSettings(REAL);
  await press('Turn on real orders…');
  if (order !== '') {
    await userEvent.type(screen.getByLabelText('Most in one order, in US dollars'), order);
  }
  await userEvent.type(screen.getByLabelText('Most in one day, in US dollars'), day);
  await press('Continue');
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(mockServices.mac.count(`POST ${PATH}/on/challenge`)).toBe(0);
});

test('never signs limits that the owner did not type', async () => {
  await openSettings(REAL);
  mockServices.mac.on(`POST ${PATH}/on/challenge`, {
    body: challenge({ ...LIMITS, largest_day: '90000' }),
  });
  await enterLimits();
  expect(await screen.findByText('Not confirmed')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Turn on with Face ID' })).toBeNull();
});

test('turns off with one tap and without Face ID', async () => {
  await openSettings(REAL, ON);
  const { mac, vault } = mockServices;
  mac.on(`POST ${PATH}/off`, () => {
    mac.on(`GET ${PATH}`, { body: OFF });
    return new Error('the answer was lost');
  });
  await press('Turn off real orders');
  expect(await screen.findByText('They are off')).toBeOnTheScreen();
  expect(screen.queryByText('Real orders may still be on')).toBeNull();
  expect(vault.sign).not.toHaveBeenCalled();
});

test('warns when turning off did not work', async () => {
  await openSettings(REAL, ON);
  mockServices.mac.on(`POST ${PATH}/off`, new Error('offline'));
  await press('Turn off real orders');
  expect(await screen.findByText('Real orders may still be on')).toBeOnTheScreen();
});

test('says what is missing at moomoo', async () => {
  await openSettings(REAL, { ...ON, allowed_by_broker: false });
  expect(await screen.findByText('moomoo does not allow orders yet')).toBeOnTheScreen();
});
