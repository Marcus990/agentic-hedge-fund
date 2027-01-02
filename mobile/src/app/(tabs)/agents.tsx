import { router } from 'expo-router';
import { useState } from 'react';

import type { CompanyStudy, RunReport } from '@/api';
import {
  AppText,
  describeScores,
  List,
  ListRow,
  Notice,
  ResourceView,
  ScoreBars,
  Screen,
  Section,
  SessionNotice,
} from '@/components';
import { RunLine } from '@/features/map/RunLine';
import { TeamMap } from '@/features/map/TeamMap';
import { useTeam } from '@/features/map/use-team';
import { Unfinished } from '@/features/research/RunStatus';
import { concern, scoresOf } from '@/features/research/scores';

export default function AgentsScreen() {
  const resource = useTeam();
  // The regular updates are silent. Only a pull by hand shows the spinner.
  const [isPulled, setIsPulled] = useState(false);
  return (
    <Screen
      title="Agents"
      mode={null}
      isRefreshing={isPulled && resource.isRefreshing}
      onRefresh={() => {
        setIsPulled(true);
        resource.refresh();
      }}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ team, run }) => (
          <>
            <RunLine team={team} />
            <TeamMap team={team} />
            {run !== null && <Report run={run} />}
          </>
        )}
      </ResourceView>
      <ListRow
        title="AI Models"
        detail="Choose a model for each agent"
        onPress={() => router.push('/models')}
      />
      <ListRow
        title="Influence"
        detail="How much each agent and source counts"
        onPress={() => router.push('/influence')}
      />
      <ListRow
        title="Track record"
        detail="How past ideas and each desk did"
        onPress={() => router.push('/results')}
      />
    </Screen>
  );
}

function Report({ run }: { run: RunReport }) {
  return (
    <Section title="Companies Studied">
      <AppText variant="small" tone="muted">
        Research, not advice to buy
      </AppText>
      {run.outcome !== 'running' && <Unfinished run={run} />}
      {run.stopped_at !== null && (
        <Notice tone="info" title={`It stopped at “${run.stopped_at}”`}>
          {run.stopped_because}
        </Notice>
      )}
      {run.companies.length === 0 && (
        <AppText tone="muted">No company has been studied in this run.</AppText>
      )}
      <List>
        {run.companies.map((company) => (
          <CompanyRow key={company.symbol} company={company} />
        ))}
      </List>
    </Section>
  );
}

function CompanyRow({ company }: { company: CompanyStudy }) {
  const { symbol, company_name: name, skeptic_memo: memo } = company;
  const title = name ?? symbol;
  const worry = memo === null ? 'No decision reached' : concern(memo);
  const scores = scoresOf(company);
  return (
    <ListRow
      badge={symbol}
      title={title}
      detail={worry}
      trailing={<ScoreBars scores={scores} />}
      label={`${title}. ${worry}. ${describeScores(scores)}`}
      onPress={() => router.push({ pathname: '/company/[symbol]', params: { symbol } })}
    />
  );
}
