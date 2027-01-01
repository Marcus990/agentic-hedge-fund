import { useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';

import { useAccount } from '@/accounts';
import { ResourceView, Screen, SessionNotice } from '@/components';
import { SellForm } from '@/features/portfolio/SellForm';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function SellScreen() {
  const { symbol } = useLocalSearchParams<{ symbol: string }>();
  const { client } = usePairedSession();
  const { account } = useAccount();
  const resource = useResource(
    useCallback(() => client.portfolio(account.id), [client, account.id]),
  );
  return (
    <Screen
      title={`Sell ${symbol}`}
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ holdings }) => (
          <SellForm symbol={symbol} holding={holdings.find((item) => item.symbol === symbol)} />
        )}
      </ResourceView>
    </Screen>
  );
}
