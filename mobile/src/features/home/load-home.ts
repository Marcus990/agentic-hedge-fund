import { asApiError, type ApiClient, type PortfolioView, type TodayView } from '@/api';

export interface Home {
  today: TodayView;
  /** Empty until there are figures for the account. */
  portfolio: PortfolioView | null;
  /** Why moomoo gave no figures, in words for the owner. */
  problem: string | null;
}

const NO_FIGURES = ['portfolio_unavailable', 'broker_not_connected', 'broker_unavailable'] as const;

/** Ideas must still show when there are no account figures yet. */
export async function loadHome(client: ApiClient, accountId: string): Promise<Home> {
  const [today, figures] = await Promise.all([
    client.today(accountId),
    client.portfolio(accountId).then(
      (portfolio) => ({ portfolio, problem: null }),
      (reason: unknown) => {
        const error = asApiError(reason);
        if (!NO_FIGURES.some((code) => error.is(code))) throw error;
        const isFromBroker = !error.is('portfolio_unavailable');
        return { portfolio: null, problem: isFromBroker ? error.message : null };
      },
    ),
  ]);
  return { today, ...figures };
}
