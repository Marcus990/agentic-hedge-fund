import { SAVED } from '@/testing/fake-services';

import { createConnectionStore } from '../connection-store';

function setUp(initial: string | null = null) {
  let item = initial;
  const keychain = {
    WHEN_UNLOCKED_THIS_DEVICE_ONLY: 6,
    getItemAsync: jest.fn(async () => item),
    setItemAsync: jest.fn(async (_key: string, value: string, _options?: object) => {
      item = value;
    }),
    deleteItemAsync: jest.fn(async () => {
      item = null;
    }),
  };
  return { keychain, store: createConnectionStore(keychain) };
}

test('keeps the connection on this device only, until it is cleared', async () => {
  const { keychain, store } = setUp();
  expect(await store.load()).toBeNull();
  await store.save(SAVED);
  expect(keychain.setItemAsync.mock.calls[0]?.[2]).toMatchObject({ keychainAccessible: 6 });
  expect(await store.load()).toEqual(SAVED);
  await store.clear();
  expect(await store.load()).toBeNull();
});

test.each(['not json', '{"baseUrl": 1}'])('refuses a damaged item: %s', async (text) => {
  await expect(setUp(text).store.load()).rejects.toThrow();
});
