import { act, screen, userEvent } from '@testing-library/react-native';
import { router } from 'expo-router';
import { renderRouter } from 'expo-router/testing-library';

import { fakeServices } from '@/testing/fake-services';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const DEVICE = '22222222-2222-4222-8222-222222222222';

async function openApp(options?: Parameters<typeof fakeServices>[0]) {
  mockServices = fakeServices(options);
  await renderRouter('./src/app', { initialUrl: options?.isPaired === false ? '/' : '/settings' });
  return mockServices;
}

test('pairs, and then shows Home', async () => {
  const { mac } = await openApp({ isPaired: false });
  mac
    .on('GET /v1/health', { body: { status: 'ok' } })
    .on('POST /v1/pairing', { status: 201, body: { device_id: DEVICE, token: 't' } });
  expect(await screen.findByText('Paper Money')).toBeOnTheScreen();
  await userEvent.type(screen.getByLabelText('Address of your Mac'), 'mac.example.ts.net');
  await userEvent.type(screen.getByLabelText('Pairing code'), 'ABCDE-FGHJK');
  await userEvent.press(screen.getByRole('button', { name: 'Pair this phone' }));
  expect(await screen.findByRole('button', { name: 'Settings' })).toBeOnTheScreen();
});

test('a scanned code fills in the form, and the owner still decides', async () => {
  mockServices = fakeServices({ isPaired: false });
  const link = new URLSearchParams({ address: 'https://mac.example.ts.net', code: 'ABCDE-FGHJK' });
  await renderRouter('./src/app', { initialUrl: `/pair?${link}` });
  expect(await screen.findByText('Filled in from a link')).toBeOnTheScreen();
  expect(screen.getByLabelText('Address of your Mac')).toHaveDisplayValue(
    'https://mac.example.ts.net',
  );
  expect(screen.getByLabelText('Pairing code')).toHaveDisplayValue('ABCDE-FGHJK');
  expect(mockServices.vault.create).not.toHaveBeenCalled();
});

test('a code scanned while the screen is open replaces the details', async () => {
  await openApp({ isPaired: false });
  await userEvent.type(await screen.findByLabelText('Pairing code'), 'OLD');
  await act(() => router.navigate('/pair?address=https%3A%2F%2Fmac.example.ts.net&code=NEW'));
  expect(await screen.findByLabelText('Pairing code')).toHaveDisplayValue('NEW');
});

test('a link with repeated details is ignored', async () => {
  mockServices = fakeServices({ isPaired: false });
  await renderRouter('./src/app', { initialUrl: '/pair?code=ONE&code=TWO' });
  expect(await screen.findByLabelText('Pairing code')).toHaveDisplayValue('');
});

test('a link does nothing on a phone that is already paired', async () => {
  mockServices = fakeServices();
  await renderRouter('./src/app', {
    initialUrl: '/pair?address=https%3A%2F%2Fevil.example&code=X',
  });
  expect(await screen.findByRole('button', { name: 'Settings' })).toBeOnTheScreen();
  expect(screen.queryByText('Connect to Your Mac')).toBeNull();
});

test('explains a failure and stays on the pairing screen', async () => {
  await openApp({ isPaired: false });
  await userEvent.press(await screen.findByRole('button', { name: 'Pair this phone' }));
  expect(screen.getByText('uv run python -m hedgefund pair')).toBeOnTheScreen();
  expect(await screen.findByText('Not paired')).toBeOnTheScreen();
  expect(screen.getByText('Enter the address of your Mac.')).toBeOnTheScreen();
});

test('cannot pair without Face ID, and says why', async () => {
  mockServices = fakeServices({ isPaired: false });
  mockServices.vault.isAvailable.mockReturnValue(false);
  await renderRouter('./src/app');
  expect(await screen.findByText('Face ID is needed first')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Pair this phone' })).toBeDisabled();
});

test('unpairing tells the Mac and removes the key and the token', async () => {
  const { mac, vault, connections } = await openApp();
  mac.on('DELETE /v1/devices/11111111-1111-4111-8111-111111111111', { status: 204 });
  await userEvent.press(await screen.findByRole('button', { name: 'Unpair this phone' }));
  expect(await screen.findByText('Connect to Your Mac')).toBeOnTheScreen();
  expect(vault.remove).toHaveBeenCalled();
  expect(connections.clear).toHaveBeenCalled();
  expect(screen.queryByText('Please note')).toBeNull();
});

test('unpairing works without the Mac, and says what is left to do', async () => {
  const { connections } = await openApp();
  await userEvent.press(await screen.findByRole('button', { name: 'Unpair this phone' }));
  expect(await screen.findByText(/Remove the phone there too/)).toBeOnTheScreen();
  expect(connections.clear).toHaveBeenCalled();
});

test('a connection that cannot be read leads to pairing with an explanation', async () => {
  mockServices = fakeServices();
  mockServices.connections.load.mockRejectedValue(new Error('damaged'));
  await renderRouter('./src/app');
  expect(await screen.findByText(/could not be read/)).toBeOnTheScreen();
});
