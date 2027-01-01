import type { AgentRecord, Results } from '@/api';
import { AppText, Card } from '@/components';
import { AGENTS } from '@/features/labels';

import { FewResultsNotice, ResultRows } from './ResultRows';

const isFinished = (results: Results) => results.finished_ideas + results.unscored_ideas > 0;

/** How stocks did after each analyst scored them, whether or not they were bought. */
export function AgentRecords({ records }: { records: readonly AgentRecord[] }) {
  const finished = records.filter(({ liked, doubted }) => isFinished(liked) || isFinished(doubted));
  if (finished.length === 0) {
    return (
      <AppText tone="muted">
        No opinion has finished yet. Each one is judged after about three months.
      </AppText>
    );
  }
  return (
    <>
      <AppText tone="muted">
        A good analyst&apos;s favorites beat the stocks it doubted. Before fees.
      </AppText>
      {finished.map((record) => (
        <AgentRecordCard key={record.agent} record={record} />
      ))}
    </>
  );
}

function AgentRecordCard({ record: { agent, liked, doubted } }: { record: AgentRecord }) {
  const groups = [
    { title: 'Stocks it liked', results: liked },
    { title: 'Stocks it doubted', results: doubted },
  ].filter(({ results }) => isFinished(results));
  return (
    <Card>
      <AppText variant="heading">{AGENTS[agent]}</AppText>
      {groups.map(({ title, results }) => (
        <ResultGroup key={title} title={title} results={results} />
      ))}
      <FewResultsNotice of={[liked, doubted]} />
    </Card>
  );
}

function ResultGroup({ title, results }: { title: string; results: Results }) {
  return (
    <>
      <AppText variant="strong">{title}</AppText>
      <ResultRows results={results} />
    </>
  );
}
