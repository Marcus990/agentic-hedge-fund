import { p256 } from '@noble/curves/nist.js';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, hexToBytes, utf8ToBytes } from '@noble/hashes/utils.js';

import { messageToSign, UnsafeChallengeError } from '../challenge';
import { canonicalJson, contentDigest } from '../digest';
import { decodeBase64Url, encodeBase64Url } from '../encoding';
import { privateKeyFromSeed, publicKeyOf, signMessage } from '../p256';
import { vectors } from './vectors';

const KEY = hexToBytes(vectors.private_key_hex);
const ORDER = JSON.parse(vectors.canonical_order) as Record<string, unknown>;
const [, purpose, nonce, subject, digest, decision] = vectors.message.split('\n') as string[];
const CHALLENGE = {
  purpose: purpose!,
  nonce: nonce!,
  subject: subject!,
  digest: digest!,
  decision: decision!,
};
const EXPECTED = { purpose: 'order-approval', subject: subject!, decision: 'approve' } as const;

function isValid(signature: string, message = vectors.message): boolean {
  return p256.verify(
    decodeBase64Url(signature),
    utf8ToBytes(message),
    decodeBase64Url(vectors.public_key),
    { prehash: true, lowS: true, format: 'compact' },
  );
}

describe('test vectors from docs/API.md', () => {
  test('canonical JSON does not depend on the order of keys', () => {
    const reversed = Object.fromEntries(Object.entries(ORDER).reverse());
    expect(canonicalJson(reversed)).toBe(vectors.canonical_order);
    expect(contentDigest(reversed)).toBe(digest);
  });

  test('builds the exact message', () => {
    const message = messageToSign(CHALLENGE, EXPECTED, ORDER);
    expect(message).toEqual(utf8ToBytes(vectors.message));
    expect(bytesToHex(sha256(message))).toBe(vectors.message_sha256);
  });

  test('derives the public key as an uncompressed point', () => {
    expect(publicKeyOf(KEY)).toBe(vectors.public_key);
    expect(vectors.public_key).toHaveLength(87);
  });

  test('signs so that only a low s is ever sent', () => {
    const signature = signMessage(utf8ToBytes(vectors.message), KEY);
    expect(signature).toHaveLength(86);
    expect(isValid(signature)).toBe(true);
    expect(isValid(vectors.valid_signature)).toBe(true);
    expect(isValid(vectors.rejected_high_s_signature)).toBe(false);
  });

  test('uses a low s for many different messages', () => {
    for (let index = 0; index < 32; index += 1) {
      expect(isValid(signMessage(utf8ToBytes(`message ${index}`), KEY), `message ${index}`)).toBe(
        true,
      );
    }
  });
});

test('canonical JSON sorts nested keys, keeps lists and leaves other scripts unescaped', () => {
  expect(canonicalJson({ b: [2, 1], a: { d: 'é"\n', c: null } })).toBe(
    '{"a":{"c":null,"d":"é\\"\\n"},"b":[2,1]}',
  );
});

describe('nothing is signed when', () => {
  test.each([
    ['the purpose differs', { purpose: 'kill-switch-off' }],
    ['the subject differs', { subject: '00000000-0000-4000-8000-000000000000' }],
    ['the decision differs', { decision: 'skip' }],
    ['the digest differs', { digest: '0'.repeat(64) }],
    ['the nonce hides another line', { nonce: `${nonce}\nx` }],
    ['the nonce is too short', { nonce: 'AAEC' }],
  ])('%s', (_, change) => {
    expect(() => messageToSign({ ...CHALLENGE, ...change }, EXPECTED, ORDER)).toThrow(
      UnsafeChallengeError,
    );
  });

  test.each([
    ['a value changed', { ...ORDER, quantity: 11 }],
    ['a decimal is written differently', { ...ORDER, limit_price: '42.50' }],
    ['a field was added', { ...ORDER, note: 'x' }],
  ])('%s after the digest was made', (_, content) => {
    expect(() => messageToSign(CHALLENGE, EXPECTED, content)).toThrow(UnsafeChallengeError);
  });
});

test('base64url has no padding and survives a round trip', () => {
  const bytes = Uint8Array.from([251, 255, 190, 0]);
  expect(encodeBase64Url(bytes)).toBe('-_--AA');
  expect(decodeBase64Url('-_--AA')).toEqual(bytes);
});

test('a seed always gives a valid key', () => {
  const key = privateKeyFromSeed(new Uint8Array(48).fill(255));
  expect(p256.utils.isValidSecretKey(key)).toBe(true);
});
