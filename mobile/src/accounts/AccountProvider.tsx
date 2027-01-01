import { createContext, useContext, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import type { Account } from '@/api';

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
}

const AccountContext = createContext<ChosenAccount | null>(null);

/**
 * Remembers which account the screens show. The app always opens with the practice
 * account, so that a real one is only ever shown on purpose.
 */
export function AccountProvider({ children }: { children: ReactNode }) {
  const [account, choose] = useState(PRACTICE);
  const value = useMemo(() => ({ account, choose }), [account]);
  return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}

export function useAccount(): ChosenAccount {
  const value = useContext(AccountContext);
  if (value === null) throw new Error('useAccount needs an AccountProvider');
  return value;
}
