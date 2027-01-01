import { Decimal } from 'decimal.js';
import { router } from 'expo-router';
import { useCallback } from 'react';
import { StyleSheet, View } from 'react-native';

import { useAccount } from '@/accounts';
import type { Account } from '@/api';
import { AppText, Button, List, ResourceView, Screen, Section, SessionNotice } from '@/components';
import { AccountRow } from '@/features/accounts/AccountRow';
import { loadAccounts, type AccountFigures } from '@/features/accounts/load-figures';
import { money } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';
import { space } from '@/theme';

export default function AccountsScreen() {
  const { client } = usePairedSession();
  const { account: chosen, choose } = useAccount();
  const resource = useResource(useCallback(() => loadAccounts(client), [client]));
  const open = (account: Account) => {
    choose(account);
    router.dismissTo('/');
  };
  const rows = (accounts: readonly AccountFigures[]) => (
    <List>
      {accounts.map((figures) => (
        <AccountRow
          key={figures.account.id}
          figures={figures}
          isShown={figures.account.id === chosen.id}
          onOpen={() => open(figures.account)}
          onManage={() =>
            router.push({ pathname: '/account/[id]', params: { id: figures.account.id } })
          }
        />
      ))}
    </List>
  );
  return (
    <Screen
      title="Accounts"
      mode={null}
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {(accounts) => {
          const real = accounts.filter(({ account }) => account.mode === 'live');
          const practice = accounts.filter(({ account }) => account.mode === 'paper');
          return (
            <>
              {real.length > 0 && (
                <>
                  <Total accounts={real} />
                  <Section title="Real money">{rows(real)}</Section>
                </>
              )}
              <Section title="Practice">{rows(practice)}</Section>
            </>
          );
        }}
      </ResourceView>
      <Button label="Add an account" kind="secondary" onPress={() => router.push('/add-account')} />
    </Screen>
  );
}

/** Practice money is never counted, and a missing account is never counted as zero. */
function Total({ accounts }: { accounts: readonly AccountFigures[] }) {
  const values = accounts.flatMap(({ portfolio }) => portfolio?.total_value ?? []);
  if (values.length === 0) return null;
  const isWhole = values.length === accounts.length;
  return (
    <View style={styles.total}>
      <AppText variant="small" tone="muted">
        {isWhole ? 'Total real money' : `Total of ${values.length} of ${accounts.length} accounts`}
      </AppText>
      <AppText variant="display" numberOfLines={1} adjustsFontSizeToFit>
        {money(Decimal.sum(...values).toFixed())}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({ total: { gap: space.xs } });
