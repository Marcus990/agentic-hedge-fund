import { AppText, Card, ResourceView, Screen, SessionNotice } from '@/components';
import { ResearchCard } from '@/features/team/ResearchCard';
import { TrackRecordCard } from '@/features/team/TrackRecordCard';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function TeamScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.team);
  return (
    <Screen title="Team" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ track_records: records, research }) => (
          <>
            <AppText variant="heading">Results so far</AppText>
            {records.length === 0 && (
              <Card>
                <AppText>
                  No idea has finished yet. Each one is judged about three months after it was made.
                </AppText>
              </Card>
            )}
            {records.map((record) => (
              <TrackRecordCard key={record.name} record={record} />
            ))}
            <AppText variant="heading">Latest research</AppText>
            {research.length === 0 && (
              <Card>
                <AppText>
                  The team has not brought an idea yet. That is normal, because most stocks do not
                  pass its checks.
                </AppText>
              </Card>
            )}
            {research.map((item) => (
              <ResearchCard key={item.pitch.id} research={item} />
            ))}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
