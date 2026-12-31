import type { TrackRecord } from '@/api';
import { AppText, Card } from '@/components';

import { FewResultsNotice, ResultRows } from './ResultRows';

export function TrackRecordCard({ record }: { record: TrackRecord }) {
  return (
    <Card>
      <AppText variant="heading">{record.name}</AppText>
      <ResultRows results={record} />
      <FewResultsNotice of={[record]} />
    </Card>
  );
}
