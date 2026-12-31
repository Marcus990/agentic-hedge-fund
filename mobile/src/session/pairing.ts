import { asApiError, createClient, parseAddress, type Fetch } from '@/api';
import type { KeyVault } from '@/signing';

import type { ConnectionStore, SavedConnection } from './connection-store';

export interface PairingInput {
  address: string;
  code: string;
  deviceName: string;
}

/** Pairing stopped. The message says why and what to do next. */
export class PairingError extends Error {
  override readonly name = 'PairingError';
}

const NEW_CODE_NEEDED =
  'Create a new code on your Mac and try again. If this phone then appears twice in Settings, remove the older one.';

/**
 * Pairs this phone with a Mac.
 *
 * The code works once, so everything that can fail on the phone or on the way to
 * the Mac is checked before the code is sent. A failure leaves no key behind.
 */
export async function pairPhone(
  { fetch, vault, connections }: { fetch: Fetch; vault: KeyVault; connections: ConnectionStore },
  input: PairingInput,
): Promise<SavedConnection> {
  const address = parseAddress(input.address);
  if (!address.ok) throw new PairingError(address.reason);
  const code = input.code.trim();
  const deviceName = input.deviceName.trim();
  if (code === '') throw new PairingError('Enter the pairing code shown on your Mac.');
  if (deviceName === '') throw new PairingError('Enter a name for this phone.');

  const client = createClient(fetch, { baseUrl: address.url, token: null });
  await client.health();
  const publicKey = await vault.create();
  try {
    const { token, device_id: deviceId } = await client
      .pair({ code, device_name: deviceName, public_key: publicKey })
      .catch((reason: unknown) => {
        const error = asApiError(reason);
        throw error.outcomeIsUnknown
          ? new PairingError(`${error.message} The code may have been used. ${NEW_CODE_NEEDED}`)
          : error;
      });
    const connection = { baseUrl: address.url, token, deviceId };
    await connections.save(connection).catch(() => {
      throw new PairingError(`This phone could not save the connection. ${NEW_CODE_NEEDED}`);
    });
    return connection;
  } catch (error) {
    await vault.remove();
    throw error;
  }
}
