import { p256 } from '@noble/curves/nist.js';

import { encodeBase64Url } from './encoding';

/** Random bytes that are reduced to a private key without a measurable bias. */
export const KEY_SEED_BYTES = p256.lengths.seed ?? 48;

export function privateKeyFromSeed(seed: Uint8Array): Uint8Array {
  return p256.utils.randomSecretKey(seed);
}

/** The uncompressed point: 0x04, then X and Y. */
export function publicKeyOf(privateKey: Uint8Array): string {
  return encodeBase64Url(p256.getPublicKey(privateKey, false));
}

/** ECDSA with SHA-256 as r then s, always with the lower s. The message is hashed here. */
export function signMessage(message: Uint8Array, privateKey: Uint8Array): string {
  return encodeBase64Url(
    p256.sign(message, privateKey, { prehash: true, lowS: true, format: 'compact' }),
  );
}
