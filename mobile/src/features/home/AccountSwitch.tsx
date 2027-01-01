import { router } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { Pressable, StyleSheet } from 'react-native';

import { useAccount } from '@/accounts';
import { AppText } from '@/components';
import { space, TOUCH_TARGET, useColors } from '@/theme';

/** The name of the account on the screen, which opens the others. */
export function AccountSwitch() {
  const colors = useColors();
  const { account } = useAccount();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`Account: ${account.name}`}
      accessibilityHint="Shows your other accounts"
      onPress={() => router.push('/accounts')}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
    >
      <AppText variant="strong">{account.name}</AppText>
      <SymbolView name="chevron.down" size={13} tintColor={colors.muted} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { minHeight: TOUCH_TARGET, flexDirection: 'row', alignItems: 'center', gap: space.xs },
  pressed: { opacity: 0.6 },
});
