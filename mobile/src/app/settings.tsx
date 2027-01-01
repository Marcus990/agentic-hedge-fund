import { router } from 'expo-router';

import { ListRow, Screen, SessionNotice } from '@/components';
import { ConnectionCard } from '@/features/settings/ConnectionCard';
import { DevicesCard } from '@/features/settings/DevicesCard';
import { KillSwitchCard } from '@/features/settings/KillSwitchCard';

export default function SettingsScreen() {
  return (
    <Screen title="Settings" mode={null}>
      <SessionNotice />
      <KillSwitchCard />
      <ListRow
        title="Accounts"
        detail="Names, new accounts and real orders"
        label="Open accounts"
        onPress={() => router.push('/accounts')}
      />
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
