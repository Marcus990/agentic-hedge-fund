import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { PRACTICE } from '@/accounts';
import type { Account } from '@/api';
import { fakeServices } from '@/testing/fake-services';
import { portfolio, today } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const OTHER: Account = {
  id: '22222222-2222-4222-8222-222222222222',
  name: 'Bold ideas',
  mode: 'paper',
  created_at: '2026-01-05T14:00:00Z',
};
const REAL: Account = {
  id: '33333333-3333-4333-8333-333333333333',
  name: 'TFSA',
  mode: 'live',
  created_at: '2026-01-05T14:00:00Z',
};
const MOOMOO = 'GET /v1/accounts/moomoo';
const CONNECT = 'POST /v1/accounts/moomoo';
const found = { name: 'My account', ending: '6543', is_cash: true, connected_as: null };
const CREATE = 'POST /v1/accounts';
const press = async (name: string | RegExp) =>
  userEvent.press(await screen.findByRole('button', { name }));

beforeEach(async () => {
  mockServices = fakeServices();
  mockServices.mac
    .on('GET /v1/today', { body: today })
    .on('GET /v1/portfolio', { body: portfolio })
    .on(`GET /v1/today?account_id=${OTHER.id}`, { body: { ...today, ideas: [] } })
    .on(`GET /v1/portfolio?account_id=${OTHER.id}`, {
      body: { ...portfolio, total_value: '5000', cash: '5000', holdings: [] },
    })
    .on('GET /v1/accounts', { body: [PRACTICE, OTHER] })
    .on(MOOMOO, { body: [found] })
    .on(`GET /v1/today?account_id=${REAL.id}`, {
      body: {
        ...today,
        ideas: [{ ...today.ideas[0], ticket: null, blocked_because: ['It only shows.'] }],
      },
    })
    .on(`GET /v1/portfolio?account_id=${REAL.id}`, {
      body: {
        ...portfolio,
        total_value: '2500.25',
        can_sell: false,
        other_holdings: [
          {
            name: 'Shopify',
            code: 'CA.SHOP',
            quantity: '3',
            currency: 'CAD',
            market_value: '450',
          },
        ],
      },
    });
  await renderRouter('./src/app');
  await press('Account: Practice');
});

test('switching shows the other account and nothing of the first', async () => {
  await press(/^Bold ideas/);
  expect(await screen.findByText('US$5,000.00')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Account: Bold ideas' })).toBeOnTheScreen();
  expect(screen.queryByText('US$616.00')).toBeNull();
});

test('never shows the money of one account under the name of another', async () => {
  mockServices.mac.on(`GET /v1/portfolio?account_id=${OTHER.id}`, new Error('offline'));
  await press(/^Bold ideas/);
  expect(await screen.findByText('No connection to your Mac')).toBeOnTheScreen();
  expect(screen.queryByText('US$616.00')).toBeNull();
});

test('a new practice account opens at once', async () => {
  let sent: unknown;
  mockServices.mac.on(CREATE, ({ body }) => {
    sent = body;
    return { status: 201, body: OTHER };
  });
  await userEvent.type(await screen.findByLabelText('Name'), ' Bold ideas ');
  await press('Create account');
  expect(await screen.findByText('US$5,000.00')).toBeOnTheScreen();
  expect(sent).toEqual({ name: 'Bold ideas', starting_cash: '10000' });
});

test('a missing name or a bad amount is never sent', async () => {
  await press('Create account');
  expect(await screen.findByText('Give the account a name.')).toBeOnTheScreen();
  await userEvent.type(screen.getByLabelText('Name'), 'Bold');
  await userEvent.type(screen.getByLabelText('Starting money, in US dollars'), 'x');
  await press('Create account');
  expect(await screen.findByText('Enter an amount such as 10000.')).toBeOnTheScreen();
  expect(mockServices.mac.count(CREATE)).toBe(0);
});

test('shows why the Mac refused a name', async () => {
  mockServices.mac.refuse(CREATE, 409, 'account_name_taken', 'This name is taken.');
  await userEvent.type(await screen.findByLabelText('Name'), 'Practice');
  await press('Create account');
  expect(await screen.findByText('This name is taken.')).toBeOnTheScreen();
});

test('a real account is marked as real money and cannot be traded', async () => {
  let sent: unknown;
  mockServices.mac.on(CONNECT, ({ body }) => {
    sent = body;
    return { status: 201, body: REAL };
  });
  await press('Show this account');
  expect(await screen.findByText('US$2,500.25')).toBeOnTheScreen();
  expect(sent).toEqual({ name: 'My account', ending: '6543' });
  expect(screen.getAllByText('Real money')).not.toHaveLength(0);
  expect(screen.queryByText('Paper money')).toBeNull();
  expect(screen.getByText('450 CAD')).toBeOnTheScreen();
  expect(screen.getByText('No order in this account')).toBeOnTheScreen();
  await press(/^Acme Tools/);
  expect(await screen.findByText(/turn on real orders in Settings/)).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: /^Sell/ })).toBeNull();
});

test('figures that moomoo does not give are explained next to the ideas', async () => {
  mockServices.mac
    .on(CONNECT, { status: 201, body: REAL })
    .refuse(
      `GET /v1/portfolio?account_id=${REAL.id}`,
      503,
      'broker_unavailable',
      'Try again in a minute.',
    );
  await press('Show this account');
  expect(await screen.findByText('No figures from moomoo')).toBeOnTheScreen();
  expect(screen.getByText('Try again in a minute.')).toBeOnTheScreen();
  expect(screen.getByText('New idea')).toBeOnTheScreen();
});
