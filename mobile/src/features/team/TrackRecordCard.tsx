import type { TrackRecord } from '@/api';
import { AppText, Card, DetailRow } from '@/components';
import { AGENTS } from '@/features/labels';
import { percent } from '@/format';

/** The plan's own estimate of how little a few results prove. */
const FEW_RESULTS = 50;

export function TrackRecordCard({ record }: { record: TrackRecord }) {
  const { finished_ideas: finished, unscored_ideas: unscored } = record;
  const { average_return: ours, index_return: index } = record;
  return (
    <Card>
      <AppText variant="heading">{nameOf(record.name)}</AppText>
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
      {finished < FEW_RESULTS && (
        <AppText variant="small" tone="muted">
          Too few finished ideas to tell skill from luck.
        </AppText>
      )}
    </Card>
  );
}

function nameOf(name: string): string {
  if (name === 'team') return 'The whole team';
  return (AGENTS as Record<string, string>)[name] ?? name;
}
