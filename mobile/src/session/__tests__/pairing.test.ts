import { KeyVaultError } from '@/signing';
import { fakeServices } from '@/testing/fake-services';

import { pairPhone } from '../pairing';

const INPUT = { address: 'mac.example.ts.net', code: ' ABCDE-FGHJK ', deviceName: ' My iPhone ' };
const ID = '22222222-2222-4222-8222-222222222222';

function setUp() {
  const services = fakeServices({ isPaired: false });
  services.mac
    .on('GET /v1/health', { body: { status: 'ok' } })
    .on('POST /v1/pairing', { status: 201, body: { device_id: ID, token: 'new-token' } });
  return services;
}

test('sends the public key and saves the connection', async () => {
  const services = setUp();
  const sent: unknown[] = [];
  services.mac.on('POST /v1/pairing', ({ body, token }) => {
    sent.push(body, token);
    return { status: 201, body: { device_id: ID, token: 'new-token' } };
  });
  await pairPhone(services, INPUT);
  expect(sent).toEqual([
    { code: 'ABCDE-FGHJK', device_name: 'My iPhone', public_key: 'public-key' },
    null,
  ]);
  expect(services.connections.save).toHaveBeenCalledWith({
    baseUrl: 'https://mac.example.ts.net',
    token: 'new-token',
    deviceId: ID,
  });
});

test.each([
  ['address', { address: 'http://mac.example.ts.net' }],
  ['code', { code: ' ' }],
  ['name', { deviceName: '' }],
])('a bad %s stops before anything happens', async (_, change) => {
  const services = setUp();
  await expect(pairPhone(services, { ...INPUT, ...change })).rejects.toThrow();
  expect(services.mac.requests).toEqual([]);
  expect(services.vault.create).not.toHaveBeenCalled();
});

test('makes no key when the Mac cannot be reached', async () => {
  const services = setUp();
  services.mac.on('GET /v1/health', new Error('offline'));
  await expect(pairPhone(services, INPUT)).rejects.toThrow(/cannot be reached/);
  expect(services.vault.create).not.toHaveBeenCalled();
});

test('does not use the code when Face ID fails', async () => {
  const services = setUp();
  services.vault.create.mockRejectedValue(new KeyVaultError('cancelled'));
  await expect(pairPhone(services, INPUT)).rejects.toThrow(/cancelled/);
  expect(services.mac.count('POST /v1/pairing')).toBe(0);
});

test('a wrong code leaves no key behind and shows the reason from the Mac', async () => {
  const services = setUp();
  services.mac.refuse('POST /v1/pairing', 403, 'pairing_code_invalid', 'This code is wrong.');
  await expect(pairPhone(services, INPUT)).rejects.toThrow('This code is wrong.');
  expect(services.vault.remove).toHaveBeenCalled();
  expect(services.connections.save).not.toHaveBeenCalled();
});

test('says that the code may be used up when no answer arrives', async () => {
  const services = setUp();
  services.mac.on('POST /v1/pairing', new Error('connection lost'));
  await expect(pairPhone(services, INPUT)).rejects.toThrow(/may have been used.*new code/);
  expect(services.mac.count('POST /v1/pairing')).toBe(1);
  expect(services.vault.remove).toHaveBeenCalled();
});

test('leaves no key behind when the connection cannot be saved', async () => {
  const services = setUp();
  services.connections.save.mockRejectedValue(new Error('keychain'));
  await expect(pairPhone(services, INPUT)).rejects.toThrow(/could not save/);
  expect(services.vault.remove).toHaveBeenCalled();
});
