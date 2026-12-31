import { router } from 'expo-router';

import { AppText, ResourceView, Screen, SessionNotice } from '@/components';
import { PreferencesForm } from '@/features/settings/PreferencesForm';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function PreferencesScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.preferences);
  return (
    <Screen title="Preferences and limits">
      <SessionNotice />
      <AppText>These rules apply to every idea. No agent can change or skip them.</AppText>
      <ResourceView resource={resource}>
        {(preferences) => <PreferencesForm initial={preferences} onSaved={() => router.back()} />}
      </ResourceView>
    </Screen>
  );
}
