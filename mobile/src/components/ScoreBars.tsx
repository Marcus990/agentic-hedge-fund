import { StyleSheet, View } from 'react-native';

import { useColors } from '@/theme';

/** One analyst's score from 1 to 5, or `null` if it gave no usable answer. */
export interface Score {
  name: string;
  score: number | null;
}

const HIGHEST = 5;
const LIKED = 4;
const HEIGHT = 32;

/** One bar for each analyst, so a glance shows how much the team agrees. */
export function ScoreBars({ scores }: { scores: readonly Score[] }) {
  const colors = useColors();
  return (
    <View accessible accessibilityLabel={describeScores(scores)} style={styles.bars}>
      {scores.map(({ name, score }) => (
        <View key={name} style={[styles.track, { backgroundColor: colors.raised }]}>
          <View
            style={{
              height: ((score ?? 0) / HIGHEST) * HEIGHT,
              borderRadius: styles.track.borderRadius,
              backgroundColor: (score ?? 0) >= LIKED ? colors.accent : colors.muted,
            }}
          />
        </View>
      ))}
    </View>
  );
}

/** One score as steps, for a row that already names the analyst. */
export function ScoreMeter({ score }: { score: number }) {
  const colors = useColors();
  const fill = score >= LIKED ? colors.accent : colors.muted;
  return (
    <View style={styles.meter}>
      {Array.from({ length: HIGHEST }, (_, step) => (
        <View
          key={step}
          style={[styles.step, { backgroundColor: step < score ? fill : colors.raised }]}
        />
      ))}
    </View>
  );
}

export function describeScores(scores: readonly Score[]): string {
  return scores
    .map(({ name, score }) => `${name}: ${score === null ? 'no answer' : `${score} out of 5`}`)
    .join(', ');
}

const styles = StyleSheet.create({
  meter: { flexDirection: 'row', gap: 4 },
  step: { width: 16, height: 8, borderRadius: 4 },
  bars: { flexDirection: 'row', alignItems: 'flex-end', gap: 4 },
  track: {
    width: 8,
    height: HEIGHT,
    justifyContent: 'flex-end',
    borderRadius: 4,
    overflow: 'hidden',
  },
});
