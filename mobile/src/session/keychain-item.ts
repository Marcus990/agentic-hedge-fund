import type * as SecureStore from 'expo-secure-store';
import type { z } from 'zod';

/** One small thing that the phone remembers between launches. */
export interface SavedItem<T> {
  load(): Promise<T | null>;
  save(value: T): Promise<void>;
  clear(): Promise<void>;
}

export type Keychain = Pick<
  typeof SecureStore,
  'deleteItemAsync' | 'getItemAsync' | 'setItemAsync' | 'WHEN_UNLOCKED_THIS_DEVICE_ONLY'
>;

/** Kept in the Keychain, for this device only. Whatever is read back is checked first. */
export function createKeychainItem<T>(
  keychain: Keychain,
  name: string,
  schema: z.ZodType<T>,
): SavedItem<T> {
  const options = {
    keychainService: `agentic-hedge-fund.${name}`,
    keychainAccessible: keychain.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  };
  return {
    async load() {
      const text = await keychain.getItemAsync(name, options);
      return text === null ? null : schema.parse(JSON.parse(text));
    },
    save: (value) => keychain.setItemAsync(name, JSON.stringify(value), options),
    clear: () => keychain.deleteItemAsync(name, options),
  };
}
