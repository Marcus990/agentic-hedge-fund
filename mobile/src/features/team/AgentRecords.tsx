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
      <Card>
        <AppText>
          No opinion has finished yet. About three months after an analyst scores a stock, you can
          see here if it was right.
        </AppText>
      </Card>
    );
  }
  return (
    <>
      <AppText tone="muted">
        A useful analyst&apos;s favorites do better than the stocks it doubted. Fees are not
        included, because these are opinions and not trades.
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
