import { useCallback, useState } from 'react';

import type { Account } from '@/api';
import { Button, Card, Notice, TextField } from '@/components';
import { useAction } from '@/hooks/use-action';
import { usePairedSession } from '@/session';

import { LONGEST_NAME } from './names';

const DOLLARS = /^\d{1,8}(\.\d{1,2})?$/;

/** Only ever opens an account with practice money. The Mac offers no other kind here. */
export function NewPaperAccount({ onCreated }: { onCreated: (account: Account) => void }) {
  const { client } = usePairedSession();
  const [name, setName] = useState('');
  const [cash, setCash] = useState('10000');
  const create = useAction(
    useCallback(async () => {
      const amount = cash.trim().replaceAll(',', '');
      if (name.trim() === '') throw new Error('Give the account a name.');
      if (!DOLLARS.test(amount)) throw new Error('Enter an amount such as 10000.');
      onCreated(await client.createPaperAccount(name.trim(), amount));
    }, [cash, client, name, onCreated]),
  );
  return (
    <>
      {create.error !== null && (
        <Notice tone="danger" title="No account was made">
          {create.error}
        </Notice>
      )}
      <Card>
        <TextField
          label="Name"
          value={name}
          onChangeText={setName}
          placeholder="Bold ideas"
          maxLength={LONGEST_NAME}
        />
        <TextField
          label="Starting money, in US dollars"
          value={cash}
          onChangeText={setCash}
          keyboardType="decimal-pad"
        />
        <Button label="Create account" busy={create.isBusy} onPress={create.run} />
      </Card>
    </>
  );
}
