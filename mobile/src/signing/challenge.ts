import { utf8ToBytes } from '@noble/hashes/utils.js';

import { contentDigest } from './digest';

const DOMAIN = 'agentic-hedge-fund/signed-action/v1';
const NONCE = /^[A-Za-z0-9_-]{43}$/;

export type Purpose =
  | 'order-approval'
  | 'kill-switch-off'
  | 'preferences-change'
  | 'position-close'
  | 'live-trading-on';

export interface Challenge {
  purpose: string;
  nonce: string;
  subject: string;
  digest: string;
  decision: string;
}

/** What the person is about to agree to, known by the app and not taken from the server. */
export interface Expected {
  purpose: Purpose;
  subject: string;
  decision: string;
}

/** Something about a challenge does not add up, so nothing may be signed. */
export class UnsafeChallengeError extends Error {
  override readonly name = 'UnsafeChallengeError';

  constructor() {
    super('The details from your Mac do not match each other, so this cannot be confirmed.');
  }
}

/**
 * Returns the bytes to sign, or throws if they would mean anything else than the
 * content on the screen. Any field that the app does not know is missing from
 * `content`, which changes the digest and therefore stops the signature too.
 */
export function messageToSign(
  challenge: Challenge,
  expected: Expected,
  content: unknown,
): Uint8Array {
  const isExpected =
    challenge.purpose === expected.purpose &&
    challenge.subject === expected.subject &&
    challenge.decision === expected.decision &&
    NONCE.test(challenge.nonce) &&
    challenge.digest === contentDigest(content);
  if (!isExpected) throw new UnsafeChallengeError();
  const { purpose, nonce, subject, digest, decision } = challenge;
  return utf8ToBytes([DOMAIN, purpose, nonce, subject, digest, decision].join('\n'));
}
