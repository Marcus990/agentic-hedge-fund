import { router } from 'expo-router';

import { AppText, Button, Card, Screen, SessionNotice } from '@/components';
import { ConnectionCard } from '@/features/settings/ConnectionCard';
import { DevicesCard } from '@/features/settings/DevicesCard';
import { KillSwitchCard } from '@/features/settings/KillSwitchCard';

export default function SettingsScreen() {
  return (
    <Screen title="Settings">
      <SessionNotice />
      <KillSwitchCard />
      <Card>
        <AppText variant="heading">Preferences and limits</AppText>
        <AppText>How much risk is allowed, how often to trade, and what to leave out.</AppText>
        <Button
          label="Open preferences"
          kind="secondary"
          onPress={() => router.push('/preferences')}
        />
      </Card>
      <DevicesCard />
      <ConnectionCard />
    </Screen>
  );
}
