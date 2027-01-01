import { ActivityIndicator, Pressable, StyleSheet } from 'react-native';

import { radius, space, TOUCH_TARGET, useColors, type Colors } from '@/theme';

import { AppText } from './AppText';

type Kind = 'primary' | 'secondary' | 'danger';

interface ButtonProps {
  label: string;
  onPress: () => void;
  kind?: Kind;
  disabled?: boolean;
  /** Shows progress and ignores taps, so one tap never starts the same action twice. */
  busy?: boolean;
  hint?: string;
}

export function Button({ label, onPress, kind = 'primary', disabled, busy, hint }: ButtonProps) {
  const palette = paletteFor(kind, useColors());
  const isOff = Boolean(disabled || busy);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={hint}
      accessibilityState={{ disabled: isOff, busy: Boolean(busy) }}
      disabled={isOff}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: palette.fill },
        pressed && styles.pressed,
        disabled && styles.disabled,
      ]}
    >
      {busy && <ActivityIndicator color={palette.text} />}
      <AppText variant="strong" style={[styles.label, { color: palette.text }]}>
        {label}
      </AppText>
    </Pressable>
  );
}

function paletteFor(kind: Kind, colors: Colors) {
  switch (kind) {
    case 'primary':
      return { fill: colors.accent, text: colors.onAccent };
    case 'secondary':
      return { fill: colors.raised, text: colors.text };
    case 'danger':
      return { fill: colors.danger, text: colors.onDanger };
  }
}

const styles = StyleSheet.create({
  button: {
    minHeight: TOUCH_TARGET,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
    borderRadius: radius.pill,
  },
  label: { textAlign: 'center', flexShrink: 1 },
  pressed: { opacity: 0.75 },
  disabled: { opacity: 0.45 },
});
