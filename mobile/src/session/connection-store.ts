import type * as SecureStore from 'expo-secure-store';
import { z } from 'zod';

const NAME = 'connection';

const SavedConnection = z.object({
  baseUrl: z.string(),
  token: z.string(),
  deviceId: z.string(),
});
export type SavedConnection = z.infer<typeof SavedConnection>;

export interface ConnectionStore {
  load(): Promise<SavedConnection | null>;
  save(connection: SavedConnection): Promise<void>;
  clear(): Promise<void>;
}

type Keychain = Pick<
  typeof SecureStore,
  'deleteItemAsync' | 'getItemAsync' | 'setItemAsync' | 'WHEN_UNLOCKED_THIS_DEVICE_ONLY'
>;

/**
 * Keeps the address and token in the Keychain, for this device only.
 *
 * Face ID is not needed to read them: the token shows data and can stop things,
 * but it cannot approve anything without the key in the vault.
 */
export function createConnectionStore(keychain: Keychain): ConnectionStore {
  const options = {
    keychainService: 'agentic-hedge-fund.connection',
    keychainAccessible: keychain.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  };
  return {
    async load() {
      const text = await keychain.getItemAsync(NAME, options);
      return text === null ? null : SavedConnection.parse(JSON.parse(text));
    },
    save: (connection) => keychain.setItemAsync(NAME, JSON.stringify(connection), options),
    clear: () => keychain.deleteItemAsync(NAME, options),
  };
}
