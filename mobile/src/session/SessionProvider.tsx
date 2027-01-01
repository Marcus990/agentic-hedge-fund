import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import { createClient, type Account, type ApiClient, type Fetch } from '@/api';
import type { KeyVault } from '@/signing';

import type { ConnectionStore, SavedConnection } from './connection-store';
import type { SavedItem } from './keychain-item';
import { pairPhone, type PairingInput } from './pairing';

/** Everything outside React that the app uses. Tests pass fakes. */
export interface Services {
  fetch: Fetch;
  vault: KeyVault;
  connections: ConnectionStore;
  /** The account that the screens showed last. */
  chosenAccount: SavedItem<Account>;
}

export interface PairedSession {
  status: 'paired';
  client: ApiClient;
  baseUrl: string;
  deviceId: string;
  /** The Mac stopped accepting this phone, so only pairing again helps. */
  isRevoked: boolean;
}

type SessionState =
  { status: 'loading' } | { status: 'unpaired'; message: string | null } | PairedSession;

interface SessionContextValue {
  state: SessionState;
  faceIdIsAvailable: () => boolean;
  /** True while Face ID may be on the screen. */
  isAuthenticating: boolean;
  /** Asks for Face ID, then signs. */
  sign: KeyVault['sign'];
  pair: (input: PairingInput) => Promise<void>;
  /** Forgets the Mac and destroys the key. Tells the Mac first, if it can be reached. */
  unpair: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({
  services,
  children,
}: {
  services: Services;
  children: ReactNode;
}) {
  const [state, setState] = useState<SessionState>({ status: 'loading' });
  const [isAuthenticating, setIsAuthenticating] = useState(false);
  const { fetch, vault, connections, chosenAccount } = services;

  const open = useCallback(
    ({ baseUrl, token, deviceId }: SavedConnection) => {
      const onPairingLost = () =>
        setState((current) =>
          current.status === 'paired' ? { ...current, isRevoked: true } : current,
        );
      const client = createClient(fetch, { baseUrl, token, onPairingLost });
      setState({ status: 'paired', client, baseUrl, deviceId, isRevoked: false });
    },
    [fetch],
  );

  useEffect(() => {
    connections.load().then(
      (saved) => (saved === null ? setState({ status: 'unpaired', message: null }) : open(saved)),
      () =>
        setState({
          status: 'unpaired',
          message: 'The saved connection could not be read. Reopen the app, or pair again.',
        }),
    );
  }, [connections, open]);

  const withFaceId = useCallback(async <T,>(action: () => Promise<T>): Promise<T> => {
    setIsAuthenticating(true);
    return action().finally(() => setIsAuthenticating(false));
  }, []);
  const sign = useCallback<KeyVault['sign']>(
    (message, prompt) => withFaceId(() => vault.sign(message, prompt)),
    [vault, withFaceId],
  );

  const value = useMemo<SessionContextValue>(
    () => ({
      state,
      faceIdIsAvailable: () => vault.isAvailable(),
      isAuthenticating,
      sign,
      pair: async (input) =>
        open(await withFaceId(() => pairPhone({ fetch, vault, connections }, input))),
      unpair: async () => {
        if (state.status !== 'paired') return;
        const macKnows =
          state.isRevoked ||
          (await state.client.revokeDevice(state.deviceId).then(
            () => true,
            () => false,
          ));
        await vault.remove();
        await connections.clear();
        await chosenAccount.clear();
        setState({
          status: 'unpaired',
          message: macKnows
            ? null
            : 'This phone forgot your Mac, but your Mac could not be told. Remove the phone there too.',
        });
      },
    }),
    [state, isAuthenticating, vault, fetch, connections, chosenAccount, open, sign, withFaceId],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const value = useContext(SessionContext);
  if (value === null) throw new Error('useSession needs a SessionProvider');
  return value;
}

/** For screens that only exist while the phone is paired. */
export function usePairedSession(): PairedSession {
  const { state } = useSession();
  if (state.status !== 'paired') throw new Error('this screen needs a paired phone');
  return state;
}
