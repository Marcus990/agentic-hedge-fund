import { StyleSheet, View } from 'react-native';

import type { Account } from '@/api';
import { radius, space, useColors } from '@/theme';

import { AppText } from './AppText';

/** On every screen, so practice money and real money can never be mistaken for each other. */
export function MoneyLabel({ mode }: { mode: Account['mode'] }) {
  const colors = useColors();
  const isReal = mode === 'live';
  return (
    <View style={[styles.label, { backgroundColor: isReal ? colors.danger : colors.surface }]}>
      <AppText
        variant="small"
        tone="accent"
        style={isReal && { color: colors.onDanger, fontWeight: '700' }}
      >
        {isReal ? 'Real money' : 'Paper money'}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  label: {
    paddingHorizontal: 12,
    paddingVertical: space.xs,
    borderRadius: radius.pill,
  },
});
