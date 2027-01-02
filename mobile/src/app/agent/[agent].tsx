import { router, useLocalSearchParams } from 'expo-router';

import type { AgentActivity, AgentRole, CompanyStudy } from '@/api';
import {
  AppText,
  Card,
  DetailRow,
  List,
  ListRow,
  ResourceView,
  ScoreMeter,
  Screen,
  Section,
} from '@/components';
import { AGENTS } from '@/features/labels';
import { STATE_WORDS } from '@/features/map/MapBox';
import { agentLook, sourceLook } from '@/features/map/people';
import { Purpose } from '@/features/map/Purpose';
import { useTeam } from '@/features/map/use-team';
import { concern } from '@/features/research/scores';
import { plural } from '@/format';

/** What one agent reads, whom it listens to and what it said in the latest run. */
export default function AgentScreen() {
  const { agent: role } = useLocalSearchParams<{ agent: AgentRole }>();
  const resource = useTeam();
  return (
    <Screen title={AGENTS[role] ?? role} mode={null}>
      <Purpose {...agentLook(role)} />
      <ResourceView resource={resource}>
        {({ team, run }) => {
          const agent = team.agents.find((item) => item.agent === role);
          if (agent === undefined) return <AppText tone="muted">It is not in the team.</AppText>;
          return (
            <>
              <Work agent={agent} />
              <Reads agent={agent} />
              <Findings role={role} companies={run?.companies ?? []} />
            </>
          );
        }}
      </ResourceView>
    </Screen>
  );
}

function Work({ agent: { state, symbol, accepted, rejected } }: { agent: AgentActivity }) {
  const words = STATE_WORDS[state];
  return (
    <Card>
      <DetailRow
        label="Status"
        value={symbol === null ? capitalised(words) : `Studying ${symbol}`}
      />
      <DetailRow label="Answers that passed the checks" value={String(accepted)} />
      {rejected > 0 && <DetailRow label="Not used" value={String(rejected)} />}
    </Card>
  );
}

function Reads({ agent: { reads, hears } }: { agent: AgentActivity }) {
  return (
    <Section title="What It Reads">
      <List>
        {reads.map(({ source, facts }) => (
          <ListRow
            key={source}
            title={sourceLook(source).short}
            detail={sourceLook(source).about}
            {...(facts !== null && { value: plural(facts, 'fact') })}
            onPress={() => router.push({ pathname: '/source/[source]', params: { source } })}
          />
        ))}
        {hears.length > 0 && (
          <ListRow title="Other agents" detail={hears.map((name) => AGENTS[name]).join(', ')} />
        )}
      </List>
    </Section>
  );
}

interface Finding {
  symbol: string;
  text: string;
  /** The skeptic gives none. */
  score: number | null;
}

/** The portfolio manager's ideas are on Home, because they need an answer there. */
function Findings({ role, companies }: { role: AgentRole; companies: readonly CompanyStudy[] }) {
  const found = companies.flatMap(({ symbol, scorecards, skeptic_memo: memo }): Finding[] => {
    if (role === 'skeptic') {
      return memo === null ? [] : [{ symbol, text: concern(memo), score: null }];
    }
    const card = scorecards.find(({ agent }) => agent === role);
    return card === undefined ? [] : [{ symbol, text: card.summary, score: card.score }];
  });
  if (found.length === 0) return null;
  return (
    <Section title="What It Found">
      <List>
        {found.map(({ symbol, text, score }) => (
          <ListRow
            key={symbol}
            title={symbol}
            detail={text}
            {...(score !== null && {
              trailing: <ScoreMeter score={score} />,
              label: `${symbol}, ${score} out of 5. ${text}`,
            })}
            onPress={() => router.push({ pathname: '/company/[symbol]', params: { symbol } })}
          />
        ))}
      </List>
    </Section>
  );
}

const capitalised = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
