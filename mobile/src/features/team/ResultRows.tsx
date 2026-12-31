import type { Results } from '@/api';
import { AppText, DetailRow } from '@/components';
import { percent } from '@/format';

/** The plan's own estimate of how little a few results prove. */
const FEW_RESULTS = 50;

/** What finished ideas did next to the whole market. */
export function ResultRows({ results }: { results: Results }) {
  const { finished_ideas: finished, unscored_ideas: unscored } = results;
  const { average_return: ours, index_return: index } = results;
  return (
    <>
      <DetailRow label="Finished ideas" value={String(finished)} />
      {unscored > 0 && (
        <DetailRow
          label="Finished without a price"
          value={String(unscored)}
          explanation="Not part of the average. They can hide a large loss."
        />
      )}
      {ours !== null && <DetailRow label="Average result" value={percent(ours)} />}
      {index !== null && (
        <DetailRow
          label="The whole market"
          value={percent(index)}
          explanation="What a simple fund of the 500 largest US companies did over the same time."
        />
      )}
    </>
  );
}

export function FewResultsNotice({ of }: { of: readonly Results[] }) {
  if (of.every((results) => results.finished_ideas >= FEW_RESULTS)) return null;
  return (
    <AppText variant="small" tone="muted">
      Too few finished ideas to tell skill from luck.
    </AppText>
  );
}
