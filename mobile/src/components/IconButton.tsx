import { SymbolView, type SFSymbol } from 'expo-symbols';
import { Pressable, StyleSheet } from 'react-native';

import { radius, TOUCH_TARGET, useColors } from '@/theme';

interface IconButtonProps {
  symbol: SFSymbol;
  /** Read aloud, because an icon alone says nothing. */
  label: string;
  onPress: () => void;
}

export function IconButton({ symbol, label, onPress }: IconButtonProps) {
  const colors = useColors();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: colors.surface },
        pressed && styles.pressed,
      ]}
    >
      <SymbolView name={symbol} size={22} tintColor={colors.text} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: TOUCH_TARGET,
    height: TOUCH_TARGET,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.pill,
  },
  pressed: { opacity: 0.6 },
});
