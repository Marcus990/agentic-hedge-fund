import { router, useLocalSearchParams } from 'expo-router';

import {
  AppText,
  Card,
  DetailRow,
  List,
  ListRow,
  ResourceView,
  Screen,
  Section,
  WebLink,
} from '@/components';
import { AGENTS } from '@/features/labels';
import { sourceLook } from '@/features/map/people';
import { Purpose } from '@/features/map/Purpose';
import { useTeam } from '@/features/map/use-team';
import { dateTime, plural } from '@/format';

/** What a source gave in the latest run, and which agents read it. */
export default function SourceScreen() {
  const { source: name } = useLocalSearchParams<{ source: string }>();
  const resource = useTeam();
  const { short, about, why, origin } = sourceLook(name);
  return (
    <Screen title={short} mode={null}>
      <Purpose about={about} why={why} />
      {origin !== null && (
        <Card>
          <DetailRow label="Comes from" value={origin.publisher} />
          <DetailRow label="Cost" value={origin.cost} />
          {origin.url !== null && (
            <WebLink label={`Open ${new URL(origin.url).hostname}`} url={origin.url} />
          )}
        </Card>
      )}
      <ResourceView resource={resource}>
        {({ team }) => {
          const steps = team.sources.find(({ source }) => source === name)?.steps ?? [];
          const readers = team.agents.flatMap(({ agent, reads }) => {
            const inflow = reads.find(({ source }) => source === name);
            return inflow === undefined ? [] : [{ agent, facts: inflow.facts }];
          });
          return (
            <>
              <Section title="In the Latest Run">
                {steps.length === 0 && <AppText tone="muted">It was not used yet.</AppText>}
                <List>
                  {steps.map((step) => (
                    <ListRow
                      key={step.name}
                      title={step.name.charAt(0).toUpperCase() + step.name.slice(1)}
                      detail={dateTime(step.finished_at)}
                      notes={[step.failed ? `Problem: ${step.detail}` : step.detail]}
                    />
                  ))}
                </List>
              </Section>
              {readers.length > 0 && (
                <Section title="Who Reads It">
                  <List>
                    {readers.map(({ agent, facts }) => (
                      <ListRow
                        key={agent}
                        title={AGENTS[agent]}
                        {...(facts !== null && { value: plural(facts, 'fact') })}
                        onPress={() =>
                          router.push({ pathname: '/agent/[agent]', params: { agent } })
                        }
                      />
                    ))}
                  </List>
                </Section>
              )}
            </>
          );
        }}
      </ResourceView>
    </Screen>
  );
}
