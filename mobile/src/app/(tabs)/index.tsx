import { Notice, ResourceView, Screen, SessionNotice } from '@/components';
import { RunStatusCard } from '@/features/research/RunStatusCard';
import { IdeaCard } from '@/features/today/IdeaCard';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function TodayScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.today);
  return (
    <Screen title="Today" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ ideas, kill_switch_is_on: isStopped, latest_run: run }) => (
          <>
            {isStopped && (
              <Notice tone="caution" title="The kill switch is on">
                Nothing can be approved or sent. You can turn it off in Settings.
              </Notice>
            )}
            {ideas.map((idea) => (
              <IdeaCard key={idea.ticket?.order.id ?? idea.pitch?.id} idea={idea} />
            ))}
            <RunStatusCard run={run} hasIdeas={ideas.length > 0} />
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
