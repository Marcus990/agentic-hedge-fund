import { fetch } from 'expo/fetch';
import { getRandomBytesAsync } from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';

import { createChosenAccountStore } from '@/accounts';
import { createConnectionStore, type Services } from '@/session';
import { createKeyVault } from '@/signing';

/** The only place where the app is connected to the phone and the network. */
export const services: Services = {
  fetch,
  // Not `getRandomBytes`: that one can fall back to Math.random in development builds.
  vault: createKeyVault(SecureStore, getRandomBytesAsync),
  connections: createConnectionStore(SecureStore),
  chosenAccount: createChosenAccountStore(SecureStore),
};
