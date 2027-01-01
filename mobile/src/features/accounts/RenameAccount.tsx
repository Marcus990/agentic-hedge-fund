import { useCallback, useState } from 'react';

import type { Account } from '@/api';
import { Button, Card, Notice, TextField } from '@/components';
import { useAction } from '@/hooks/use-action';
import { usePairedSession } from '@/session';

import { LONGEST_NAME } from './names';

interface RenameAccountProps {
  account: Account;
  onRenamed: () => void;
}

export function RenameAccount({ account, onRenamed }: RenameAccountProps) {
  const { client } = usePairedSession();
  const [name, setName] = useState(account.name);
  const wanted = name.trim();
  const rename = useAction(
    useCallback(async () => {
      await client.renameAccount(account.id, wanted);
      onRenamed();
    }, [account.id, client, onRenamed, wanted]),
  );
  return (
    <>
      {rename.error !== null && (
        <Notice tone="danger" title="The name did not change">
          {rename.error}
        </Notice>
      )}
      <Card>
        <TextField
          label="Name"
          value={name}
          onChangeText={setName}
          maxLength={LONGEST_NAME}
          returnKeyType="done"
        />
        <Button
          label="Save name"
          busy={rename.isBusy}
          disabled={wanted === '' || wanted === account.name}
          onPress={rename.run}
        />
      </Card>
    </>
  );
}
