import { router } from 'expo-router';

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
  SessionNotice,
} from '@/components';
import { Unfinished } from '@/features/research/RunStatus';
import { firstSentence, scoresOf } from '@/features/research/scores';
import { dateTime } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function ResearchScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.latestRun);
  return (
    <Screen title="Research" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>{(run) => <Report run={run} />}</ResourceView>
      <ListRow
        title="Track record"
        detail="How past ideas and each analyst did"
        onPress={() => router.push('/results')}
      />
    </Screen>
  );
}

function Report({ run }: { run: RunReport }) {
  return (
    <>
      <AppText variant="small" tone="muted">
        {dateTime(run.started_at)} · Research, not advice to buy
      </AppText>
      <Unfinished run={run} />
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
    </>
  );
}

function CompanyRow({ company }: { company: CompanyStudy }) {
  const { symbol, company_name: name, skeptic_memo: memo } = company;
  const title = name ?? symbol;
  const concern = memo === null ? 'No decision reached' : firstSentence(memo.strongest_case);
  const scores = scoresOf(company);
  return (
    <ListRow
      badge={symbol}
      title={title}
      detail={concern}
      trailing={<ScoreBars scores={scores} />}
      label={`${title}. ${concern} ${describeScores(scores)}`}
      onPress={() => router.push({ pathname: '/company/[symbol]', params: { symbol } })}
    />
  );
}
