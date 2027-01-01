import { useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';

import { useAccount } from '@/accounts';
import { AppText, Card, DetailRow, ResourceView, Screen, SessionNotice } from '@/components';
import { RenameAccount } from '@/features/accounts/RenameAccount';
import { RealOrdersCard } from '@/features/settings/RealOrdersCard';
import { date } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

/** Everything that belongs to one account and not to the whole app. */
export default function AccountScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { client } = usePairedSession();
  const { sync } = useAccount();
  const resource = useResource(client.accounts);
  const { data, refresh } = resource;
  useEffect(() => {
    if (data !== null) sync(data);
  }, [data, sync]);
  const account = data?.find((item) => item.id === id);
  return (
    <Screen
      title={account?.name ?? 'Account'}
      mode={account?.mode ?? null}
      isRefreshing={resource.isRefreshing}
      onRefresh={refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {() =>
          account === undefined ? (
            <AppText tone="muted">This account does not exist.</AppText>
          ) : (
            <>
              <RenameAccount key={account.name} account={account} onRenamed={refresh} />
              <Card>
                <DetailRow
                  label="Held at"
                  value={account.mode === 'live' ? 'moomoo' : 'This app'}
                />
                <DetailRow label="Added" value={date(account.created_at)} />
              </Card>
              {account.mode === 'live' && <RealOrdersCard account={account} />}
            </>
          )
        }
      </ResourceView>
    </Screen>
  );
}
