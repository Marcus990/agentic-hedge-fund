import { SymbolView } from 'expo-symbols';
import { useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { space, TOUCH_TARGET, useColors } from '@/theme';

import { AppText } from './AppText';

interface DisclosureProps {
  title: string;
  /** Shown beside the title. Say what it means in `label`. */
  trailing?: ReactNode;
  label?: string;
  /** A line below, for one of several in a list. */
  hasDivider?: boolean;
  children: ReactNode;
}

/** Keeps the detail one tap away, so that a page opens short. */
export function Disclosure({
  title,
  trailing,
  label = title,
  hasDivider = true,
  children,
}: DisclosureProps) {
  const colors = useColors();
  const [isOpen, setIsOpen] = useState(false);
  return (
    <View style={hasDivider && [styles.divider, { borderBottomColor: colors.border }]}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={label}
        accessibilityState={{ expanded: isOpen }}
        onPress={() => setIsOpen((open) => !open)}
        style={({ pressed }) => [styles.row, pressed && styles.pressed]}
      >
        <AppText variant="strong" style={styles.title}>
          {title}
        </AppText>
        {trailing}
        <SymbolView
          name={isOpen ? 'chevron.up' : 'chevron.down'}
          size={14}
          tintColor={colors.muted}
        />
      </Pressable>
      {isOpen && <View style={styles.content}>{children}</View>}
    </View>
  );
}

const styles = StyleSheet.create({
  divider: { borderBottomWidth: StyleSheet.hairlineWidth },
  row: {
    minHeight: TOUCH_TARGET + 8,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
  },
  title: { flex: 1 },
  pressed: { opacity: 0.6 },
  content: { gap: space.sm, paddingBottom: space.md },
});
