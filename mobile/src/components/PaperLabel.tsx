import { StyleSheet, View } from 'react-native';

import { radius, space, useColors } from '@/theme';

import { AppText } from './AppText';

/** On every screen, so practice money can never be mistaken for real money. */
export function PaperLabel() {
  const colors = useColors();
  return (
    <View style={[styles.label, { backgroundColor: colors.surface }]}>
      <AppText variant="small" tone="accent">
        Paper money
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
