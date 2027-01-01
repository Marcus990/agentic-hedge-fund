import { router } from 'expo-router';

import { useAccount } from '@/accounts';
import { ListRow, Screen, SessionNotice } from '@/components';
import { ConnectionCard } from '@/features/settings/ConnectionCard';
import { DevicesCard } from '@/features/settings/DevicesCard';
import { KillSwitchCard } from '@/features/settings/KillSwitchCard';
import { RealOrdersCard } from '@/features/settings/RealOrdersCard';

export default function SettingsScreen() {
  const { account } = useAccount();
  return (
    <Screen title="Settings">
      <SessionNotice />
      <KillSwitchCard />
      {account.mode === 'live' && <RealOrdersCard key={account.id} account={account} />}
      <ListRow
        title="Preferences and limits"
        detail="How much risk, how often, what to leave out"
        label="Open preferences"
        onPress={() => router.push('/preferences')}
      />
      <DevicesCard />
      <ConnectionCard />
    </Screen>
  );
}
