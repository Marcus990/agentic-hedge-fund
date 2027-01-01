import { router } from 'expo-router';
import { useCallback } from 'react';

import { useAccount } from '@/accounts';
import { AppText, List, ListRow, ResourceView, Screen, Section, SessionNotice } from '@/components';
import { AgentRecords } from '@/features/team/AgentRecords';
import { TrackRecordCard } from '@/features/team/TrackRecordCard';
import { date } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function ResultsScreen() {
  const { client } = usePairedSession();
  const { account } = useAccount();
  const resource = useResource(useCallback(() => client.team(account.id), [client, account.id]));
  return (
    <Screen title="Track record" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ track_records: records, agent_records: agents, research }) => (
          <>
            <Section title="Ideas">
              {records.length === 0 && (
                <AppText tone="muted">
                  No idea has finished yet. Each one is judged after about three months.
                </AppText>
              )}
              {records.map((record) => (
                <TrackRecordCard key={record.name} record={record} />
              ))}
            </Section>
            <Section title="Analysts">
              <AgentRecords records={agents} />
            </Section>
            {research.length > 0 && (
              <Section title="Past ideas">
                <List>
                  {research.map(({ pitch }) => (
                    <ListRow
                      key={pitch.id}
                      badge={pitch.symbol}
                      title={pitch.company_name}
                      detail={date(pitch.created_at)}
                      onPress={() =>
                        router.push({ pathname: '/idea/[id]', params: { id: pitch.id } })
                      }
                    />
                  ))}
                </List>
              </Section>
            )}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
