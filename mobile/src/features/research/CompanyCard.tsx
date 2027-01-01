import { StyleSheet, View } from 'react-native';

import type { CompanyStudy, RejectionReason, Scorecard } from '@/api';
import { AppText, Card } from '@/components';
import { AGENTS } from '@/features/labels';
import { percent } from '@/format';
import { space } from '@/theme';

const REASONS: Record<RejectionReason, string> = {
  refused: 'The AI model declined to answer.',
  truncated: 'The answer was cut off.',
  invalid_output: 'The answer could not be read.',
  failed_checks: 'The answer did not pass the fact checks, so it was not used.',
  model_unavailable: 'The AI model did not answer.',
};

/** What each agent said about one company, including the ones that gave no usable answer. */
export function CompanyCard({ company }: { company: CompanyStudy }) {
  const { symbol, scorecards, skeptic_memo: memo, gaps } = company;
  return (
    <Card>
      <AppText variant="heading">{symbol}</AppText>
      {scorecards.map((card) => (
        <Finding key={card.id} card={card} />
      ))}
      {memo !== null && (
        <View style={styles.finding}>
          <AppText variant="strong">{AGENTS.skeptic}: the case against</AppText>
          <AppText>{memo.strongest_case}</AppText>
        </View>
      )}
      {gaps.map(({ agent, reason }, index) => (
        <View key={index} style={styles.finding}>
          <AppText variant="strong">{AGENTS[agent]}: no answer to use</AppText>
          <AppText tone="muted">{REASONS[reason]}</AppText>
        </View>
      ))}
    </Card>
  );
}

/** One analyst's opinion. Shared by every screen that shows research. */
export function Finding({ card }: { card: Scorecard }) {
  return (
    <View style={styles.finding}>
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
  );
}

const styles = StyleSheet.create({ finding: { gap: space.xs, paddingVertical: space.xs } });
