import { screen } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { PRACTICE } from '@/accounts';
import { fakeServices, type FakeMac } from '@/testing/fake-services';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const MOOMOO = 'GET /v1/accounts/moomoo';
const found = { name: 'My account', ending: '6543', is_cash: false, connected_as: null };

async function open(answer: (mac: FakeMac) => unknown) {
  mockServices = fakeServices();
  mockServices.mac.on('GET /v1/accounts', { body: [PRACTICE] });
  answer(mockServices.mac);
  await renderRouter('./src/app', { initialUrl: '/add-account' });
}

test('says how to connect moomoo, and the practice part still works', async () => {
  await open((mac) => mac.refuse(MOOMOO, 503, 'broker_not_connected', 'Sign in on your Mac.'));
  expect(await screen.findByText('Sign in on your Mac.')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Create account' })).toBeOnTheScreen();
});

test('warns about an account that can borrow', async () => {
  await open((mac) => mac.on(MOOMOO, { body: [found] }));
  expect(await screen.findByText('Number ending in 6543 · Can borrow')).toBeOnTheScreen();
});

test.each([
  ['already shown', [{ ...found, connected_as: 'TFSA' }], 'All of them are in the app already.'],
  ['missing', [], 'moomoo shows no account that can hold US stocks.'],
])('offers nothing when the account is %s', async (_, body, message) => {
  await open((mac) => mac.on(MOOMOO, { body }));
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Show this account' })).toBeNull();
});
