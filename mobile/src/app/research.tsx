import type { RunReport } from '@/api';
import { AppText, Card, Notice, ResourceView, Screen, SessionNotice } from '@/components';
import { CompanyCard } from '@/features/research/CompanyCard';
import { Unfinished } from '@/features/research/RunStatusCard';
import { dateTime } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function ResearchScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.latestRun);
  return (
    <Screen
      title="Latest research"
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>{(run) => <Report run={run} />}</ResourceView>
    </Screen>
  );
}

function Report({ run }: { run: RunReport }) {
  return (
    <>
      <Notice tone="info" title="Research, not advice to buy">
        These are single opinions from AI agents. Only an idea on the Today screen has been through
        the whole team and the safety rules.
      </Notice>
      <Unfinished run={run} />
      <Card>
        <AppText variant="small" tone="muted">
          Started {dateTime(run.started_at)}
        </AppText>
        {run.finished_at !== null && (
          <AppText variant="small" tone="muted">
            Ended {dateTime(run.finished_at)}
          </AppText>
        )}
        {run.stopped_at !== null && (
          <AppText>
            It stopped at “{run.stopped_at}”: {run.stopped_because}
          </AppText>
        )}
        {run.companies.length === 0 && <AppText>No company has been studied in this run.</AppText>}
      </Card>
      {run.companies.map((company) => (
        <CompanyCard key={company.symbol} company={company} />
      ))}
    </>
  );
}
