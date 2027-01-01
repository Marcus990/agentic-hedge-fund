import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import type { OrderView } from '@/api';
import { fakeServices } from '@/testing/fake-services';
import { order, orderChallenge, ticket } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const SELL = 'POST /v1/positions/ACME/sell';
const APPROVE = `POST /v1/tickets/${order.id}/approve`;
const sellOrder: OrderView = { ...order, pitch_id: null, side: 'sell', quantity: 12 };
const holding = {
  symbol: 'ACME',
  name: 'Acme Tools, Inc.',
  kind: 'stock',
  sector: null,
  quantity: '12',
  average_cost: '30',
  market_price: '43',
  opened_at: '2026-01-02T15:00:00Z',
  market_value: '516',
  unrealized_gain: '156',
  weight: '0.05',
  review_reasons: [],
  stopped_trading: false,
};
const portfolio = {
  as_of: new Date().toISOString(),
  cash: '100',
  total_value: '616',
  unrealized_gain: '156',
  holdings: [holding],
};
const sale = (warnings: string[] = [], content = sellOrder) => ({
  ticket: ticket({ order: content, notional: '510' }),
  warnings,
});
const press = async (name: string) => userEvent.press(await screen.findByRole('button', { name }));

beforeEach(async () => {
  mockServices = fakeServices();
  mockServices.mac
    .on('GET /v1/portfolio', { body: portfolio })
    .on(SELL, { body: sale() })
    .on(`POST /v1/tickets/${order.id}/challenge`, { body: orderChallenge(sellOrder, '510') });
  await renderRouter('./src/app', { initialUrl: '/portfolio' });
  await press('Sell ACME…');
});

async function enter(amount: string) {
  await userEvent.type(await screen.findByLabelText('Shares to sell'), amount);
  await press('Continue');
}

test('sells everything only after Face ID', async () => {
  const { mac, vault } = mockServices;
  let asked: unknown;
  mac
    .on(SELL, ({ body }) => {
      asked = body;
      return { body: sale() };
    })
    .on(APPROVE, { body: ticket({ order: sellOrder, state: 'submitted' }) });
  await press('Choose all of them');
  await press('Continue');
  expect(await screen.findByText('Sell 12 shares of ACME')).toBeOnTheScreen();
  expect(asked).toEqual({ quantity: 12 });
  expect(vault.sign).not.toHaveBeenCalled();
  expect(mac.count(APPROVE)).toBe(0);
  await press('Approve with Face ID');
  expect(await screen.findByText('Sent')).toBeOnTheScreen();
  expect(vault.sign).toHaveBeenCalledTimes(1);
});

test('shows warnings before the order', async () => {
  mockServices.mac.on(SELL, { body: sale(['Bought in the last 90 days.']) });
  await enter('12');
  expect(await screen.findByText('• Bought in the last 90 days.')).toBeOnTheScreen();
  expect(screen.queryByText('Sell 12 shares of ACME')).toBeNull();
  await press('Review the order');
  expect(await screen.findByText('Sell 12 shares of ACME')).toBeOnTheScreen();
});

test.each(['', '0', '1.5', '-3', 'all'])('does not send "%s"', async (amount) => {
  if (amount === '') await press('Continue');
  else await enter(amount);
  expect(await screen.findByText(/Enter a whole number of shares/)).toBeOnTheScreen();
  expect(mockServices.mac.count(SELL)).toBe(0);
});

test.each([
  ['a purchase', { ...sellOrder, side: 'buy' as const }],
  ['another stock', { ...sellOrder, symbol: 'OTHR' }],
  ['another amount', { ...sellOrder, quantity: 120 }],
])('does not open %s', async (_, content) => {
  mockServices.mac.on(SELL, { body: sale([], content) });
  await enter('12');
  expect(await screen.findByText(/prepared a different order/)).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Approve with Face ID' })).toBeNull();
});

test('shows why the Mac refused', async () => {
  mockServices.mac.refuse(SELL, 409, 'not_enough_shares', 'You hold fewer shares than that.');
  await enter('13');
  expect(await screen.findByText('You hold fewer shares than that.')).toBeOnTheScreen();
});
