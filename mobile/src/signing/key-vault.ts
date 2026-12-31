import type * as SecureStore from 'expo-secure-store';

import { decodeBase64Url, encodeBase64Url } from './encoding';
import { KEY_SEED_BYTES, privateKeyFromSeed, publicKeyOf, signMessage } from './p256';

const KEY_NAME = 'approval-key';
const SERVICE = 'agentic-hedge-fund.approval-key';

export type KeyVaultFailure =
  /** Face ID is off, not set up, or not allowed for this app. */
  | 'unavailable'
  | 'cancelled'
  /** There is no key, or iOS destroyed it because the enrolled faces changed. */
  | 'missing'
  | 'failed';

const MESSAGES: Record<KeyVaultFailure, string> = {
  unavailable:
    'Face ID is not available. Set it up in the Settings app and allow it for this app. Approvals stay off until then.',
  cancelled: 'Face ID was cancelled, so nothing was confirmed.',
  missing:
    'The approval key is gone. This happens when Face ID is changed or reset. Pair this phone again to create a new key.',
  failed: 'Face ID did not work, so nothing was confirmed. Try again.',
};

export class KeyVaultError extends Error {
  override readonly name = 'KeyVaultError';

  constructor(readonly failure: KeyVaultFailure) {
    super(MESSAGES[failure]);
  }
}

export interface KeyVault {
  isAvailable(): boolean;
  /** Replaces any earlier key, proves that Face ID opens the new one, and returns its public half. */
  create(): Promise<string>;
  /** Asks for Face ID every time. The prompt says what is being confirmed. */
  sign(message: Uint8Array, prompt: string): Promise<string>;
  remove(): Promise<void>;
}

type Keychain = Pick<
  typeof SecureStore,
  | 'canUseBiometricAuthentication'
  | 'deleteItemAsync'
  | 'getItemAsync'
  | 'setItemAsync'
  | 'WHEN_PASSCODE_SET_THIS_DEVICE_ONLY'
>;

/** See docs/adr/0004-approval-key-on-the-phone.md for what this protects and what it does not. */
export function createKeyVault(
  keychain: Keychain,
  /** Must be cryptographically secure in every build. */
  randomBytes: (count: number) => Promise<Uint8Array>,
): KeyVault {
  const options = {
    keychainService: SERVICE,
    keychainAccessible: keychain.WHEN_PASSCODE_SET_THIS_DEVICE_ONLY,
    requireAuthentication: true,
  };
  const remove = () => keychain.deleteItemAsync(KEY_NAME, options);

  /** Without this check, some failures would look like a missing key. */
  const requireFaceId = () => {
    if (!keychain.canUseBiometricAuthentication()) throw new KeyVaultError('unavailable');
  };

  const read = async (prompt: string): Promise<Uint8Array> => {
    requireFaceId();
    let stored: string | null;
    try {
      stored = await keychain.getItemAsync(KEY_NAME, { ...options, authenticationPrompt: prompt });
    } catch (error) {
      throw new KeyVaultError(wasCancelled(error) ? 'cancelled' : 'failed');
    }
    if (stored === null) throw new KeyVaultError('missing');
    return decodeBase64Url(stored);
  };

  return {
    isAvailable: () => keychain.canUseBiometricAuthentication(),

    async create() {
      requireFaceId();
      const seed = await randomBytes(KEY_SEED_BYTES);
      const privateKey = privateKeyFromSeed(seed);
      const publicKey = publicKeyOf(privateKey);
      // Changing an existing item would ask for Face ID against the old key.
      await remove();
      await keychain.setItemAsync(KEY_NAME, encodeBase64Url(privateKey), options);
      seed.fill(0);
      privateKey.fill(0);
      try {
        const readBack = await read('Check that Face ID can open the new approval key');
        if (publicKeyOf(readBack) !== publicKey) throw new KeyVaultError('failed');
        readBack.fill(0);
      } catch (error) {
        await remove();
        throw error;
      }
      return publicKey;
    },

    async sign(message, prompt) {
      const privateKey = await read(prompt);
      try {
        return signMessage(message, privateKey);
      } finally {
        privateKey.fill(0);
      }
    },

    remove,
  };
}

/** The library reports a cancelled prompt only through this text from iOS. */
function wasCancelled(error: unknown): boolean {
  return error instanceof Error && /user cancell?ed/i.test(error.message);
}
