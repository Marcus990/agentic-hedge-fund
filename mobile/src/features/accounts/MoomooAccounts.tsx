import { useCallback, useState } from 'react';

import type { Account, BrokerAccountView } from '@/api';
import { AppText, Button, Card, Notice, ResourceView, TextField } from '@/components';
import { useAction } from '@/hooks/use-action';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

import { LONGEST_NAME } from './names';

/** The owner signs in to moomoo on the Mac, so the phone never sees a password or a token. */
export function MoomooAccounts({ onConnected }: { onConnected: (account: Account) => void }) {
  const { client } = usePairedSession();
  const resource = useResource(client.moomooAccounts);
  return (
    <ResourceView resource={resource}>
      {(accounts) => {
        const free = accounts.filter((account) => account.connected_as === null);
        if (accounts.length === 0) {
          return <AppText tone="muted">moomoo shows no account that can hold US stocks.</AppText>;
        }
        if (free.length === 0) {
          return <AppText tone="muted">All of them are in the app already.</AppText>;
        }
        return free.map((account) => (
          <MoomooAccount key={account.ending} account={account} onConnected={onConnected} />
        ));
      }}
    </ResourceView>
  );
}

function MoomooAccount({
  account: { name: brokerName, ending, is_cash: isCash },
  onConnected,
}: {
  account: BrokerAccountView;
  onConnected: (account: Account) => void;
}) {
  const { client } = usePairedSession();
  const [name, setName] = useState(brokerName.slice(0, LONGEST_NAME));
  const connect = useAction(
    useCallback(async () => {
      if (name.trim() === '') throw new Error('Give the account a name.');
      onConnected(await client.connectMoomooAccount(name.trim(), ending));
    }, [client, ending, name, onConnected]),
  );
  return (
    <>
      {connect.error !== null && (
        <Notice tone="danger" title="Not connected">
          {connect.error}
        </Notice>
      )}
      <Card>
        <AppText variant="strong">{brokerName}</AppText>
        <AppText tone="muted">
          Number ending in {ending} · {isCash ? 'Cash account' : 'Can borrow'}
        </AppText>
        <TextField
          label="Name in this app"
          value={name}
          onChangeText={setName}
          maxLength={LONGEST_NAME}
        />
        <Button label="Show this account" busy={connect.isBusy} onPress={connect.run} />
        <AppText variant="small" tone="muted">
          This only shows it. Orders stay off until you turn them on for this account.
        </AppText>
      </Card>
    </>
  );
}
