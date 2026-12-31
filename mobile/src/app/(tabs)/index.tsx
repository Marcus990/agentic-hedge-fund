import { AppText, Card, Notice, ResourceView, Screen, SessionNotice } from '@/components';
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
        {({ ideas, kill_switch_is_on: isStopped }) => (
          <>
            {isStopped && (
              <Notice tone="caution" title="The kill switch is on">
                Nothing can be approved or sent. You can turn it off in Settings.
              </Notice>
            )}
            {ideas.length === 0 && (
              <Card>
                <AppText variant="heading">Nothing new today</AppText>
                <AppText>
                  Most days have no idea worth your attention. The team only brings one when the
                  evidence holds up, so there is nothing you need to do.
                </AppText>
              </Card>
            )}
            {ideas.map((idea) => (
              <IdeaCard key={idea.ticket?.order.id ?? idea.pitch?.id} idea={idea} />
            ))}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
