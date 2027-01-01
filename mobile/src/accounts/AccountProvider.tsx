import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import type { Account } from '@/api';
import type { SavedItem } from '@/session';

/** The paper account that every installation starts with. */
export const PRACTICE: Account = {
  id: '00000000-0000-4000-8000-000000000001',
  name: 'Practice',
  mode: 'paper',
  created_at: '2026-01-01T00:00:00Z',
};

interface ChosenAccount {
  account: Account;
  choose: (account: Account) => void;
  /** Takes over a new name, and leaves an account that no longer exists. */
  sync: (accounts: readonly Account[]) => void;
}

const AccountContext = createContext<ChosenAccount | null>(null);

interface AccountProviderProps {
  saved: SavedItem<Account>;
  children: ReactNode;
}

/** Remembers which account the screens show, also after the app was closed. */
export function AccountProvider({ saved, children }: AccountProviderProps) {
  const [account, choose] = useState<Account | null>(null);

  useEffect(() => {
    saved.load().then(
      (found) => choose(found ?? PRACTICE),
      () => choose(PRACTICE),
    );
  }, [saved]);

  useEffect(() => {
    // Only a convenience, so a failure costs one tap after the next launch.
    if (account !== null) saved.save(account).catch(() => undefined);
  }, [account, saved]);

  // Stays the same function, so that each screen passes on only what it has just loaded.
  // Otherwise two open screens with an old and a new name would take turns forever.
  const sync = useCallback(
    (accounts: readonly Account[]) =>
      choose((current) => {
        const now = accounts.find(({ id }) => id === current?.id) ?? accounts[0] ?? current;
        return now?.id === current?.id && now?.name === current?.name ? current : now;
      }),
    [],
  );

  const value = useMemo(
    () => (account === null ? null : { account, choose, sync }),
    [account, sync],
  );
  if (value === null) return null;
  return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}

export function useAccount(): ChosenAccount {
  const value = useContext(AccountContext);
  if (value === null) throw new Error('useAccount needs an AccountProvider');
  return value;
}
