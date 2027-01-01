import { useCallback, useState } from 'react';

import { useAccount } from '@/accounts';
import type { ActivityPage, TradeCounts } from '@/api';
import { useAction } from '@/hooks/use-action';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

interface Loaded {
  newest: ActivityPage;
  counts: TradeCounts;
}

/** The newest entries, plus older pages that belong to exactly that load. */
export function useActivity() {
  const { client } = usePairedSession();
  const { account } = useAccount();
  const load = useCallback(async (): Promise<Loaded> => {
    const [newest, counts] = await Promise.all([
      client.activity(null),
      client.tradeCounts(account.id),
    ]);
    return { newest, counts };
  }, [account.id, client]);
  const resource = useResource(load);
  const newest = resource.data?.newest ?? null;

  // After a refresh the older pages may no longer connect to the newest one, so they go.
  const [older, setOlder] = useState<{ after: ActivityPage; page: ActivityPage } | null>(null);
  const page = older !== null && older.after === newest ? older.page : newest;

  const showOlder = useCallback(async () => {
    if (newest === null || page === null || page.next_cursor === null) return;
    const next = await client.activity(page.next_cursor);
    setOlder({ after: newest, page: { ...next, items: [...page.items, ...next.items] } });
  }, [client, newest, page]);

  return { resource, page, older: useAction(showOlder) };
}
