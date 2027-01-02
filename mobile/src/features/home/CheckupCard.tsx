import type { CheckupView } from '@/api';
import { AppText, Card, Disclosure, type AppTextProps } from '@/components';
import { EvidenceList } from '@/features/idea/EvidenceList';
import { date } from '@/format';

const STATUSES: Record<CheckupView['status'], { text: string; tone: AppTextProps['tone'] }> = {
  steady: { text: 'Nothing important changed', tone: 'gain' },
  watch: { text: 'Something to watch', tone: 'caution' },
  look: { text: 'Worth reading about', tone: 'danger' },
};

/** What the team last found out about something you own. Never a suggestion to sell. */
export function CheckupCard({ checkup }: { checkup: CheckupView }) {
  const { text, tone } = STATUSES[checkup.status];
  return (
    <Card>
      <AppText variant="small" tone={tone}>
        {text}
      </AppText>
      <AppText variant="strong">{checkup.headline}</AppText>
      <AppText>{checkup.summary}</AppText>
      <AppText variant="small" tone="muted">
        Checked {date(checkup.created_at)}
      </AppText>
      <EvidenceList
        title="What this is based on"
        evidence={checkup.evidence}
        sources={checkup.sources}
      />
      {checkup.watch_for.length > 0 && (
        <Disclosure title="What to watch for" hasDivider={false}>
          {checkup.watch_for.map((event, index) => (
            <AppText key={index}>{event}</AppText>
          ))}
        </Disclosure>
      )}
    </Card>
  );
}
