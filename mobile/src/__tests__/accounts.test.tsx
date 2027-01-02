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
            symbol: 'SHOP',
            kind: 'cdr',
            quantity: '3',
            currency: 'CAD',
            average_cost: '100',
            market_price: '150',
            market_value: '450',
            unrealized_gain: '150',
            us_dollar_value: '360',
            weight: '0.144',
            tracks: 'SHOP',
            checkup: null,
          },
        ],
      },
    });
});

const openHome = () => renderRouter('./src/app');
const openAdding = async () => renderRouter('./src/app', { initialUrl: '/add-account' });
const tab = (name: string | RegExp) => screen.findByRole('tab', { name });
const showReal = () => mockServices.mac.on('GET /v1/accounts', { body: [PRACTICE, OTHER, REAL] });

test('switching shows the other account and nothing of the first', async () => {
  await openHome();
  await userEvent.press(await tab(/^Bold ideas/));
  expect(await screen.findByText('US$5,000.00')).toBeOnTheScreen();
  expect(await tab(/^Bold ideas/)).toBeSelected();
  expect(screen.queryByText('US$616.00')).toBeNull();
});

test('never shows the money of one account under the name of another', async () => {
  mockServices.mac.on(`GET /v1/portfolio?account_id=${OTHER.id}`, new Error('offline'));
  await openHome();
  await userEvent.press(await tab(/^Bold ideas/));
  expect(await screen.findByText('No connection to your Mac')).toBeOnTheScreen();
  expect(screen.queryByText('US$616.00')).toBeNull();
});

test('a new practice account opens at once', async () => {
  let sent: unknown;
  mockServices.mac.on(CREATE, ({ body }) => {
    sent = body;
    return { status: 201, body: OTHER };
  });
  await openAdding();
  await userEvent.type(await screen.findByLabelText('Name'), ' Bold ideas ');
  await press('Create account');
  expect(await screen.findByText('US$5,000.00')).toBeOnTheScreen();
  expect(sent).toEqual({ name: 'Bold ideas', starting_cash: '10000' });
});

test('a missing name or a bad amount is never sent', async () => {
  await openAdding();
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
  await openAdding();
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
  showReal();
  await openAdding();
  await press('Show this account');
  expect(await screen.findByText('US$2,500.25')).toBeOnTheScreen();
  expect(sent).toEqual({ name: 'My account', ending: '6543' });
  expect(screen.getAllByText('Real money')).not.toHaveLength(0);
  expect(screen.queryByText('Paper money')).toBeNull();
  expect(screen.getByText('CA$450.00')).toBeOnTheScreen();
  expect(screen.getByText('No order in this account')).toBeOnTheScreen();
  await press(/^Acme Tools/);
  expect(await screen.findByText(/turn on real orders for this account/)).toBeOnTheScreen();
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
  showReal();
  await openAdding();
  await press('Show this account');
  expect(await screen.findByText('No figures from moomoo')).toBeOnTheScreen();
  expect(screen.getByText('Try again in a minute.')).toBeOnTheScreen();
  expect(screen.getByText('New idea')).toBeOnTheScreen();
});

test('opens with the account that was shown last, with the name it has now', async () => {
  const { mac } = mockServices;
  mockServices = { ...fakeServices({ opensWith: { ...OTHER, name: 'Old name' } }), mac };
  mockServices.fetch = mac.fetch;
  await openHome();
  expect(await screen.findByText('US$5,000.00')).toBeOnTheScreen();
  expect(await tab('Bold ideas, practice')).toBeSelected();
  expect(screen.queryByText('Old name')).toBeNull();
});

test('leaves an account that no longer exists', async () => {
  const { mac } = mockServices;
  mockServices = { ...fakeServices({ opensWith: REAL }), mac };
  mockServices.fetch = mac.fetch;
  await openHome();
  expect(await screen.findByText('US$616.00')).toBeOnTheScreen();
  expect(await tab('Practice, practice')).toBeSelected();
});

test('opens with practice money when the saved account cannot be read', async () => {
  mockServices.chosenAccount.load.mockRejectedValue(new Error('damaged'));
  await openHome();
  expect(await screen.findByText('US$616.00')).toBeOnTheScreen();
});

test('remembers the account that was chosen', async () => {
  await openHome();
  await userEvent.press(await tab(/^Bold ideas/));
  expect(mockServices.chosenAccount.save).toHaveBeenLastCalledWith(OTHER);
});

describe('the overview', () => {
  const SECOND: Account = { ...REAL, id: '44444444-4444-4444-8444-444444444444', name: 'FHSA' };

  async function openOverview() {
    await openHome();
    await press('All accounts');
  }

  test('adds up real money only', async () => {
    mockServices.mac
      .on('GET /v1/accounts', { body: [PRACTICE, REAL, SECOND] })
      .on(`GET /v1/portfolio?account_id=${SECOND.id}`, {
        body: { ...portfolio, total_value: '100.10', holdings: [], unrealized_gain: '0' },
      });
    await openOverview();
    expect(await screen.findByText('Total real money')).toBeOnTheScreen();
    expect(screen.getByText('US$2,600.35')).toBeOnTheScreen();
    await press(/^FHSA/);
    expect(await tab('FHSA, real money')).toBeSelected();
  });

  test('says when the total leaves an account out', async () => {
    mockServices.mac
      .on('GET /v1/accounts', { body: [PRACTICE, REAL, SECOND] })
      .refuse(`GET /v1/portfolio?account_id=${SECOND.id}`, 503, 'broker_unavailable', 'Later.');
    await openOverview();
    expect(await screen.findByText('Total of 1 of 2 accounts')).toBeOnTheScreen();
    expect(screen.getByText('Later.')).toBeOnTheScreen();
  });

  test('renames an account everywhere', async () => {
    const { mac } = mockServices;
    let sent: unknown;
    mac.on(`PATCH /v1/accounts/${OTHER.id}`, ({ body }) => {
      sent = body;
      const renamed = { ...OTHER, name: 'Long term' };
      mac.on('GET /v1/accounts', { body: [PRACTICE, renamed] });
      return { body: renamed };
    });
    mockServices.chosenAccount.load.mockResolvedValue(OTHER);
    await openOverview();
    await press('Manage Bold ideas');
    const field = await screen.findByLabelText('Name');
    expect(screen.getByRole('button', { name: 'Save name' })).toBeDisabled();
    await userEvent.clear(field);
    await userEvent.type(field, ' Long term ');
    await press('Save name');
    expect(await screen.findByRole('header', { name: 'Long term' })).toBeOnTheScreen();
    expect(sent).toEqual({ name: 'Long term' });
    expect(mockServices.chosenAccount.save).toHaveBeenLastCalledWith(
      expect.objectContaining({ name: 'Long term' }),
    );
  });

  test('explains a name that is taken', async () => {
    mockServices.mac.refuse(
      `PATCH /v1/accounts/${OTHER.id}`,
      409,
      'account_name_taken',
      'This name is taken.',
    );
    await openOverview();
    await press('Manage Bold ideas');
    await userEvent.type(await screen.findByLabelText('Name'), '!');
    await press('Save name');
    expect(await screen.findByText('This name is taken.')).toBeOnTheScreen();
  });
});

test('a Canadian holding has a page of its own', async () => {
  showReal();
  await openHome();
  await userEvent.press(await tab(/^TFSA/));
  await userEvent.press(
    await screen.findByRole('button', { name: 'Shopify, 3 shares, CA$450.00, Up CA$150.00' }),
  );
  expect(await screen.findByText('SHOP · CDR · CAD')).toBeOnTheScreen();
  expect(screen.getByText('About US$360.00')).toBeOnTheScreen();
  expect(screen.getByLabelText('Part of the account: 14.4%')).toBeOnTheScreen();
  expect(screen.getByText('Counts toward your limit for SHOP.')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: /^Sell/ })).toBeNull();
});
