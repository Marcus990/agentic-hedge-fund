import { router } from 'expo-router';
import { useCallback } from 'react';

import { useAccount } from '@/accounts';
import { IconButton, Notice, ResourceView, Screen, SessionNotice } from '@/components';
import { AccountSwitch } from '@/features/home/AccountSwitch';
import { Balance } from '@/features/home/Balance';
import { Holdings } from '@/features/home/Holdings';
import { IdeaCard } from '@/features/home/IdeaCard';
import { loadHome } from '@/features/home/load-home';
import { RunStatus } from '@/features/research/RunStatus';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function HomeScreen() {
  const { client } = usePairedSession();
  const { account } = useAccount();
  const resource = useResource(
    useCallback(() => loadHome(client, account.id), [client, account.id]),
  );
  return (
    <Screen
      action={
        <IconButton
          symbol="person.fill"
          label="Settings"
          onPress={() => router.push('/settings')}
        />
      }
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <AccountSwitch />
      <ResourceView resource={resource}>
        {({
          today: { ideas, kill_switch_is_on: isStopped, latest_run: run },
          portfolio,
          problem,
        }) => (
          <>
            <Balance portfolio={portfolio} loadedAt={resource.loadedAt} problem={problem} />
            {isStopped && (
              <Notice tone="caution" title="The kill switch is on">
                Nothing can be approved or sent. Turn it off in Settings.
              </Notice>
            )}
            {ideas.map((idea) => (
              <IdeaCard key={idea.ticket?.order.id ?? idea.pitch?.id} idea={idea} />
            ))}
            <RunStatus run={run} hasIdeas={ideas.length > 0} />
            {portfolio !== null && <Holdings portfolio={portfolio} />}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
