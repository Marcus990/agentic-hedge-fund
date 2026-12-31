import { p256 } from '@noble/curves/nist.js';

import { decodeBase64Url } from '../encoding';
import { createKeyVault, type KeyVaultFailure } from '../key-vault';

const MESSAGE = new TextEncoder().encode('message');

function setUp() {
  const items = new Map<string, string>();
  const keychain = {
    WHEN_PASSCODE_SET_THIS_DEVICE_ONLY: 3,
    canUseBiometricAuthentication: jest.fn(() => true),
    getItemAsync: jest.fn(async (key: string, _options?: object) => items.get(key) ?? null),
    setItemAsync: jest.fn(async (key: string, value: string, _options?: object) => {
      items.set(key, value);
    }),
    deleteItemAsync: jest.fn(async (key: string, _options?: object) => {
      items.delete(key);
    }),
  };
  let next = 0;
  const randomBytes = async (count: number) => new Uint8Array(count).fill((next += 1));
  return { items, keychain, vault: createKeyVault(keychain, randomBytes) };
}

const failsWith = (failure: KeyVaultFailure) => expect.objectContaining({ failure });

test('creates a key that can sign and is not returned', async () => {
  const { vault, items } = setUp();
  const publicKey = await vault.create();
  const signature = await vault.sign(MESSAGE, 'Approve');
  expect(
    p256.verify(decodeBase64Url(signature), MESSAGE, decodeBase64Url(publicKey), { lowS: true }),
  ).toBe(true);
  expect(publicKey).not.toContain([...items.values()][0]);
});

test('requires Face ID and this device for every use of the key', async () => {
  const { vault, keychain } = setUp();
  await vault.create();
  await vault.sign(MESSAGE, 'Approve buying 10 ACME');
  const protection = { requireAuthentication: true, keychainAccessible: 3 };
  expect(keychain.setItemAsync.mock.calls[0]?.[2]).toMatchObject(protection);
  expect(keychain.getItemAsync).toHaveBeenLastCalledWith(
    'approval-key',
    expect.objectContaining({ ...protection, authenticationPrompt: 'Approve buying 10 ACME' }),
  );
  await vault.sign(MESSAGE, 'again');
  expect(keychain.getItemAsync).toHaveBeenCalledTimes(3); // one check and two signatures
});

test('pairing again makes a new key', async () => {
  const { vault } = setUp();
  expect(await vault.create()).not.toBe(await vault.create());
});

test('does nothing at all without Face ID', async () => {
  const { vault, keychain } = setUp();
  keychain.canUseBiometricAuthentication.mockReturnValue(false);
  expect(vault.isAvailable()).toBe(false);
  await expect(vault.create()).rejects.toEqual(failsWith('unavailable'));
  await expect(vault.sign(MESSAGE, 'x')).rejects.toEqual(failsWith('unavailable'));
  expect(keychain.setItemAsync).not.toHaveBeenCalled();
  expect(keychain.getItemAsync).not.toHaveBeenCalled();
});

test('keeps no key that Face ID could not open', async () => {
  const { vault, keychain, items } = setUp();
  keychain.getItemAsync.mockRejectedValueOnce(new Error('User canceled the operation.'));
  await expect(vault.create()).rejects.toEqual(failsWith('cancelled'));
  expect(items.size).toBe(0);
});

test('keeps no key that reads back differently', async () => {
  const { vault, keychain, items } = setUp();
  keychain.getItemAsync.mockResolvedValueOnce('AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE');
  await expect(vault.create()).rejects.toEqual(failsWith('failed'));
  expect(items.size).toBe(0);
});

test('explains a key that iOS destroyed, a cancelled prompt and any other failure', async () => {
  const { vault, keychain } = setUp();
  await vault.create();
  keychain.getItemAsync.mockResolvedValueOnce(null);
  await expect(vault.sign(MESSAGE, 'x')).rejects.toEqual(failsWith('missing'));
  keychain.getItemAsync.mockRejectedValueOnce(new Error('… User canceled the operation.'));
  await expect(vault.sign(MESSAGE, 'x')).rejects.toEqual(failsWith('cancelled'));
  keychain.getItemAsync.mockRejectedValueOnce(new Error('Authentication failed.'));
  await expect(vault.sign(MESSAGE, 'x')).rejects.toEqual(failsWith('failed'));
});

test('removes the key', async () => {
  const { vault, items } = setUp();
  await vault.create();
  await vault.remove();
  expect(items.size).toBe(0);
});
