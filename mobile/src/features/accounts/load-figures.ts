import { asApiError, type Account, type ApiClient, type PortfolioView } from '@/api';

export interface Figures {
  /** Empty until there are figures for the account. */
  portfolio: PortfolioView | null;
  /** Why moomoo gave no figures, in words for the owner. */
  problem: string | null;
}

const NO_FIGURES = ['portfolio_unavailable', 'broker_not_connected', 'broker_unavailable'] as const;

/** An account without figures is normal, so it is an answer and not a failure. */
export async function loadFigures(client: ApiClient, accountId: string): Promise<Figures> {
  try {
    return { portfolio: await client.portfolio(accountId), problem: null };
  } catch (reason) {
    const error = asApiError(reason);
    if (!NO_FIGURES.some((code) => error.is(code))) throw error;
    const isFromBroker = !error.is('portfolio_unavailable');
    return { portfolio: null, problem: isFromBroker ? error.message : null };
  }
}

export interface AccountFigures extends Figures {
  account: Account;
}

export async function loadAccounts(client: ApiClient): Promise<AccountFigures[]> {
  const accounts = await client.accounts();
  return Promise.all(
    accounts.map(async (account) => ({ account, ...(await loadFigures(client, account.id)) })),
  );
}
