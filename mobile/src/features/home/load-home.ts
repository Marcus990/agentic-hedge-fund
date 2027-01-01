import type { ApiClient, TodayView } from '@/api';
import { loadFigures, type Figures } from '@/features/accounts/load-figures';

export interface Home extends Figures {
  today: TodayView;
}

/** Ideas must still show when there are no account figures yet. */
export async function loadHome(client: ApiClient, accountId: string): Promise<Home> {
  const [today, figures] = await Promise.all([
    client.today(accountId),
    loadFigures(client, accountId),
  ]);
  return { today, ...figures };
}
