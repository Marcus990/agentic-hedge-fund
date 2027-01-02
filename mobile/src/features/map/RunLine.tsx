import { StyleSheet, View } from 'react-native';

import type { TeamActivity } from '@/api';
import { AppText } from '@/components';
import { dateTime } from '@/format';
import { radius, space, useColors } from '@/theme';

/** Says whether the map is live or shows the last run. */
export function RunLine({ team }: { team: TeamActivity }) {
  const colors = useColors();
  const isLive = team.outcome === 'running';
  return (
    <View style={styles.line}>
      <View style={[styles.dot, { backgroundColor: isLive ? colors.flow : colors.muted }]} />
      <AppText variant="small" tone={isLive ? 'text' : 'muted'} style={styles.text}>
        {words(team)}
      </AppText>
    </View>
  );
}

function words({ outcome, started_at: startedAt, current_step: step }: TeamActivity): string {
  if (outcome === null || startedAt === null) return 'The team has not run yet';
  if (outcome === 'running') return step === null ? 'Live' : `Live · ${STEPS[step] ?? step}`;
  return `Last run · ${dateTime(startedAt)}`;
}

/** Steps that the Mac names after an agent, in the words of the map. */
const STEPS: Record<string, string> = {
  analysts: 'Research Desks',
  skeptic: 'Short Desk',
  'check-ups': 'Monitoring',
};

const styles = StyleSheet.create({
  line: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  dot: { width: 8, height: 8, borderRadius: radius.pill },
  text: { flexShrink: 1 },
});
