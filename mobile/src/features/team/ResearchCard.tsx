import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import type { PitchView } from '@/api';
import { AppText, Button, Card } from '@/components';
import { AGENTS } from '@/features/labels';
import { dateTime, percent } from '@/format';
import { space } from '@/theme';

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
        <View key={card.id} style={styles.finding}>
          <AppText variant="strong">
            {AGENTS[card.agent]}: {card.score} out of 5
          </AppText>
          <AppText>{card.summary}</AppText>
          <AppText variant="small" tone="muted">
            {percent(card.confidence)} sure of this
          </AppText>
          {card.warnings.map((warning, index) => (
            <AppText key={index}>Warning: {warning}</AppText>
          ))}
        </View>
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

const styles = StyleSheet.create({ finding: { gap: space.xs, paddingVertical: space.xs } });
