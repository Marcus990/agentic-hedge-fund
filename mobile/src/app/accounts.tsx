import { router } from 'expo-router';

import { useAccount } from '@/accounts';
import type { Account } from '@/api';
import { List, ListRow, ResourceView, Screen, Section, SessionNotice } from '@/components';
import { MoomooAccounts } from '@/features/accounts/MoomooAccounts';
import { NewPaperAccount } from '@/features/accounts/NewPaperAccount';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function AccountsScreen() {
  const { client } = usePairedSession();
  const { account: chosen, choose } = useAccount();
  const resource = useResource(client.accounts);
  const open = (account: Account) => {
    choose(account);
    router.dismissTo('/');
  };
  return (
    <Screen title="Accounts" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>
        {(accounts) => (
          <List>
            {accounts.map((account) => (
              <ListRow
                key={account.id}
                title={account.name}
                detail={account.mode === 'paper' ? 'Practice money' : 'Real money'}
                {...(account.id === chosen.id && { value: 'Showing' })}
                onPress={() => open(account)}
              />
            ))}
          </List>
        )}
      </ResourceView>
      <Section title="Your real accounts at moomoo">
        <MoomooAccounts onConnected={open} />
      </Section>
      <Section title="New practice account">
        <NewPaperAccount onCreated={open} />
      </Section>
    </Screen>
  );
}
