import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { radius, space, useColors } from '@/theme';

export function Card({ children }: { children: ReactNode }) {
  const colors = useColors();
  return (
    <View style={[styles.card, { backgroundColor: colors.surface, borderColor: colors.border }]}>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { padding: space.md, gap: space.sm, borderRadius: radius.card, borderWidth: 1 },
});
