import { router } from 'expo-router';

import type { PitchView } from '@/api';
import { AppText, Button, Card } from '@/components';
import { Finding } from '@/features/research/CompanyCard';
import { dateTime } from '@/format';

/** What each agent found on its own, before the portfolio manager decided. */
export function ResearchCard({ research }: { research: PitchView }) {
  const { pitch, scorecards } = research;
  return (
    <Card>
      <AppText variant="heading">
        {pitch.company_name} ({pitch.symbol})
      </AppText>
      <AppText variant="small" tone="muted">
        {dateTime(pitch.created_at)}
      </AppText>
      {scorecards.map((card) => (
        <Finding key={card.id} card={card} />
      ))}
      {scorecards.length === 0 && (
        <AppText tone="muted">The separate findings were not saved for this idea.</AppText>
      )}
      <Button
        label="Read the idea"
        kind="secondary"
        hint={`Opens the idea about ${pitch.company_name}`}
        onPress={() => router.push({ pathname: '/idea/[id]', params: { id: pitch.id } })}
      />
    </Card>
  );
}
