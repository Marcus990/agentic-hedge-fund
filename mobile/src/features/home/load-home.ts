import { asApiError, type ApiClient, type PortfolioView, type TodayView } from '@/api';

export interface Home {
  today: TodayView;
  /** Empty until the Mac has figures for the account. */
  portfolio: PortfolioView | null;
}

/** Ideas must still show when there are no account figures yet. */
export async function loadHome(client: ApiClient, accountId: string): Promise<Home> {
  const [today, portfolio] = await Promise.all([
    client.today(accountId),
    client.portfolio(accountId).catch((reason: unknown) => {
      const error = asApiError(reason);
      if (error.is('portfolio_unavailable')) return null;
      throw error;
    }),
  ]);
  return { today, portfolio };
}
