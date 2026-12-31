import { readFileSync } from 'node:fs';
import { join } from 'node:path';

interface Vectors {
  private_key_hex: string;
  public_key: string;
  canonical_order: string;
  message: string;
  message_sha256: string;
  valid_signature: string;
  rejected_high_s_signature: string;
}

const DOCUMENT = readFileSync(join(__dirname, '../../../../docs/API.md'), 'utf8');
const BLOCK = /```json test-vectors\n([\s\S]*?)```/.exec(DOCUMENT)?.[1];
if (BLOCK === undefined) throw new Error('docs/API.md has no test vectors');

/** Read from the document itself, so the app, the document and the backend stay in step. */
export const vectors = JSON.parse(BLOCK) as Vectors;
