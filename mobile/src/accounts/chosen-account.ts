import { Account } from '@/api/schema.generated';
import { createKeychainItem, type Keychain } from '@/session';

/** Which account the screens showed last. It holds no money and no secret. */
export const createChosenAccountStore = (keychain: Keychain) =>
  createKeychainItem(keychain, 'account', Account);
