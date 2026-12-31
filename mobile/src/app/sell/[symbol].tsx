import { useLocalSearchParams } from 'expo-router';

import { ResourceView, Screen, SessionNotice } from '@/components';
import { SellForm } from '@/features/portfolio/SellForm';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function SellScreen() {
  const { symbol } = useLocalSearchParams<{ symbol: string }>();
  const { client } = usePairedSession();
  const resource = useResource(client.portfolio);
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
