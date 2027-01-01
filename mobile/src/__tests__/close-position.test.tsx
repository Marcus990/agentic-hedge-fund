import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { PRACTICE } from '@/accounts';
import { contentDigest } from '@/signing/digest';
import { fakeServices } from '@/testing/fake-services';
import { NONCE } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const ASK = 'POST /v1/positions/DEAD/close/challenge';
const CLOSE = 'POST /v1/positions/DEAD/close';
const change = {
  account_id: PRACTICE.id,
  symbol: 'DEAD',
  quantity: 10,
  last_traded_on: '2025-12-01',
  price_per_share: '4.5',
};
const challengeFor = (content: typeof change, proceeds = '45') => ({
  purpose: 'position-close',
  nonce: NONCE,
  subject: 'DEAD',
  digest: contentDigest(content),
  decision: 'close',
  expires_at: '2026-01-05T14:02:00Z',
  change: content,
  proceeds,
});
const press = async (name: string) => userEvent.press(await screen.findByRole('button', { name }));

beforeEach(async () => {
  mockServices = fakeServices();
  mockServices.mac.on(ASK, { body: challengeFor(change) });
  await renderRouter('./src/app', { initialUrl: '/position/DEAD' });
});

async function enter(price: string) {
  await userEvent.type(await screen.findByLabelText('Paid for each share, in US dollars'), price);
  await press('Continue');
}

test('shows the result before Face ID, then closes once', async () => {
  const { mac, vault } = mockServices;
  let sent: unknown;
  mac.on(CLOSE, ({ body }) => {
    sent = body;
    return { body: change };
  });
  await enter('4.50');
  expect(await screen.findByText('Close 10 shares of DEAD')).toBeOnTheScreen();
  expect(screen.getByLabelText('Cash you get: US$45.00')).toBeOnTheScreen();
  expect(vault.sign).not.toHaveBeenCalled();
  await press('Close with Face ID');
  expect(await screen.findByText('Position closed')).toBeOnTheScreen();
  expect(sent).toEqual({
    price_per_share: '4.5',
    answer: { nonce: NONCE, signature: 'signature' },
  });
  expect(mac.count(CLOSE)).toBe(1);
});

test.each(['', '-1', 'abc', '1.23456'])('does not send "%s"', async (price) => {
  if (price === '') await press('Continue');
  else await enter(price);
  expect(await screen.findByText(/Enter an amount such as/)).toBeOnTheScreen();
  expect(mockServices.mac.count(ASK)).toBe(0);
});

test.each([
  ['another price', challengeFor({ ...change, price_per_share: '45' }, '450')],
  ['another stock', challengeFor({ ...change, symbol: 'ACME' })],
  ['a wrong total', challengeFor(change, '450')],
])('refuses %s from the Mac', async (_, body) => {
  mockServices.mac.on(ASK, { body });
  await enter('4.5');
  expect(await screen.findByText(/do not match each other/)).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Close with Face ID' })).toBeNull();
});

test('a lost answer is never sent again', async () => {
  mockServices.mac.on(CLOSE, new Error('lost'));
  await enter('4.5');
  await press('Close with Face ID');
  expect(await screen.findByText(/Check your portfolio first/)).toBeOnTheScreen();
  expect(mockServices.mac.count(CLOSE)).toBe(1);
});

test('shows why the Mac refused', async () => {
  mockServices.mac.refuse(ASK, 409, 'position_still_trades', 'This stock had a price');
  await enter('0');
  expect(await screen.findByText('This stock had a price')).toBeOnTheScreen();
});
