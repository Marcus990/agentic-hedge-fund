import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import type { OrderProgressView, TicketView } from '@/api';
import { fakeServices } from '@/testing/fake-services';
import { order, orderChallenge, ticket } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const real = { ...order, mode: 'live' as const };
const at = (change: Partial<OrderProgressView>): OrderProgressView => ({
  state: 'working',
  filled_quantity: '0',
  average_price: null,
  problem: '',
  ...change,
});

/** Approves a real order, which then is in this state. */
async function approve(change: Partial<TicketView>) {
  mockServices = fakeServices();
  mockServices.mac
    .on(`POST /v1/tickets/${real.id}/challenge`, { body: orderChallenge(real) })
    .on(`POST /v1/tickets/${real.id}/approve`, { body: ticket({ order: real, ...change }) });
  await renderRouter('./src/app', { initialUrl: `/order/${real.id}` });
  await userEvent.press(await screen.findByRole('button', { name: 'Approve with Face ID' }));
}

const CASES: [string, Partial<TicketView>, string | RegExp, boolean][] = [
  ['Check this order in moomoo', { state: 'check_broker' }, /never sends it twice/, true],
  ['Approved, result not known yet', { state: 'approved' }, /within 5 minutes/, true],
  ['Sent to moomoo', { state: 'submitted' }, /cannot be read right now/, true],
  ['Waiting at moomoo', { state: 'submitted', progress: at({}) }, /Nothing is filled/, true],
  [
    'Partly filled',
    {
      state: 'submitted',
      progress: at({ state: 'partly_filled', filled_quantity: '3', average_price: '42.1' }),
    },
    '3 of 10 shares at US$42.10 each. The rest is still waiting.',
    true,
  ],
  [
    'Filled',
    {
      state: 'submitted',
      progress: at({ state: 'filled', filled_quantity: '10', average_price: '42.1' }),
    },
    '10 of 10 shares at US$42.10 each.',
    false,
  ],
  [
    'moomoo turned it down',
    { state: 'submitted', progress: at({ state: 'failed', problem: 'Not enough cash' }) },
    'Not enough cash',
    false,
  ],
  [
    'Ended at moomoo',
    { state: 'submitted', progress: at({ state: 'cancelled' }) },
    'Nothing was bought or sold.',
    false,
  ],
];

test('says that real money is at stake, also when Face ID asks', async () => {
  await approve({ state: 'submitted' });
  expect(screen.getByText('Real Money')).toBeOnTheScreen();
  expect(screen.getByText('Your real money at moomoo')).toBeOnTheScreen();
  const [, prompt] = mockServices.vault.sign.mock.calls[0]!;
  expect(prompt).toBe('Approve buying 10 shares of ACME with REAL money');
});

test.each(CASES)('shows "%s"', async (title, change, words, canCheckAgain) => {
  await approve(change);
  expect(await screen.findByText(title)).toBeOnTheScreen();
  expect(screen.getByText(words)).toBeOnTheScreen();
  const button = screen.queryByRole('button', { name: 'Check again' });
  expect(button !== null).toBe(canCheckAgain);
});
