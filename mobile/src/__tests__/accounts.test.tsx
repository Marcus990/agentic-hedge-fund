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
    .on('GET /v1/accounts', { body: [PRACTICE, OTHER] });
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
