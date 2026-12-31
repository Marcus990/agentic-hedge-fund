import { StyleSheet, View } from 'react-native';

import { space } from '@/theme';

import { AppText } from './AppText';

interface DetailRowProps {
  label: string;
  value: string;
  /** One plain sentence for a term that not everybody knows. */
  explanation?: string;
}

/** Read aloud as one item. The value moves below the label when the text is large. */
export function DetailRow({ label, value, explanation }: DetailRowProps) {
  return (
    <View
      accessible
      accessibilityLabel={[`${label}: ${value}`, explanation].filter(Boolean).join('. ')}
      style={styles.block}
    >
      <View style={styles.row}>
        <AppText tone="muted">{label}</AppText>
        <AppText variant="strong" style={styles.value}>
          {value}
        </AppText>
      </View>
      {explanation !== undefined && (
        <AppText variant="small" tone="muted">
          {explanation}
        </AppText>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  block: { paddingVertical: space.xs, gap: space.xs },
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    columnGap: space.md,
  },
  value: { flexShrink: 1, fontVariant: ['tabular-nums'] },
});
