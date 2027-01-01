import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import type { OrderView } from '@/api';
import { fakeServices } from '@/testing/fake-services';
import { order, orderChallenge, ticket, portfolio } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const SELL = 'POST /v1/positions/ACME/sell';
const APPROVE = `POST /v1/tickets/${order.id}/approve`;
const sellOrder: OrderView = { ...order, pitch_id: null, side: 'sell', quantity: 12 };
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
  await renderRouter('./src/app', { initialUrl: '/holding/ACME' });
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

test('leaves out shares that are in another order', async () => {
  const held = { ...portfolio.holdings[0], sellable_shares: 7 };
  mockServices.mac.on('GET /v1/portfolio', { body: { ...portfolio, holdings: [held] } });
  await renderRouter('./src/app', { initialUrl: '/sell/ACME' });
  await press('Choose all of them');
  expect(screen.getByLabelText('Shares to sell')).toHaveDisplayValue('7');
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
