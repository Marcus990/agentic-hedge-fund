import { StyleSheet, View } from 'react-native';

import { radius, space, useColors } from '@/theme';

import { AppText } from './AppText';

/** On every screen, so practice money can never be mistaken for real money. */
export function PaperLabel() {
  const colors = useColors();
  return (
    <View style={[styles.label, { borderColor: colors.accent }]}>
      <AppText variant="small" tone="accent" style={styles.text}>
        Paper trading · no real money
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  label: {
    alignSelf: 'flex-start',
    paddingHorizontal: space.sm,
    paddingVertical: space.xs,
    borderRadius: radius.control,
    borderWidth: 1,
  },
  text: { fontWeight: '600' },
});
