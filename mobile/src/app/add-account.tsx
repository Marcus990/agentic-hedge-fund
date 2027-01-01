import { router } from 'expo-router';

import { useAccount } from '@/accounts';
import type { Account } from '@/api';
import { Screen, Section, SessionNotice } from '@/components';
import { MoomooAccounts } from '@/features/accounts/MoomooAccounts';
import { NewPaperAccount } from '@/features/accounts/NewPaperAccount';

export default function AddAccountScreen() {
  const { choose } = useAccount();
  const open = (account: Account) => {
    choose(account);
    router.dismissTo('/');
  };
  return (
    <Screen title="Add an account" mode={null}>
      <SessionNotice />
      <Section title="From moomoo">
        <MoomooAccounts onConnected={open} />
      </Section>
      <Section title="New practice account">
        <NewPaperAccount onCreated={open} />
      </Section>
    </Screen>
  );
}
