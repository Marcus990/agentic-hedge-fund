import { z } from 'zod';

import { createKeychainItem, type Keychain, type SavedItem } from './keychain-item';

const SavedConnection = z.object({
  baseUrl: z.string(),
  token: z.string(),
  deviceId: z.string(),
});
export type SavedConnection = z.infer<typeof SavedConnection>;

export type ConnectionStore = SavedItem<SavedConnection>;

/**
 * Keeps the address and token of the Mac.
 *
 * Face ID is not needed to read them: the token shows data and can stop things,
 * but it cannot approve anything without the key in the vault.
 */
export function createConnectionStore(keychain: Keychain): ConnectionStore {
  return createKeychainItem(keychain, 'connection', SavedConnection);
}
