import { SymbolView } from 'expo-symbols';
import type { ReactNode } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { radius, space, useColors } from '@/theme';

import { AppText, type AppTextProps } from './AppText';

interface ListRowProps {
  title: string;
  detail?: string | undefined;
  /** Shown in full, however long they are. */
  notes?: readonly string[];
  /** Letters in the circle, such as a ticker symbol. */
  badge?: string;
  value?: string;
  valueDetail?: string;
  valueTone?: AppTextProps['tone'];
  /** Shown at the end in place of a value. Say what it means in `label`. */
  trailing?: ReactNode;
  label?: string;
  hint?: string;
  onPress?: () => void;
}

const BADGE_LETTERS = 4;

/** Rows that belong together, without the space that separates cards. */
export function List({ children }: { children: ReactNode }) {
  return <View>{children}</View>;
}

/** One line of a list. Read aloud as one item, and opens a page if it can be tapped. */
export function ListRow({
  title,
  detail,
  notes = [],
  badge,
  value,
  valueDetail,
  valueTone = 'muted',
  trailing,
  label,
  hint,
  onPress,
}: ListRowProps) {
  const colors = useColors();
  const spoken = label ?? [title, detail, value, valueDetail, ...notes].filter(Boolean).join(', ');
  return (
    <Pressable
      accessible
      accessibilityRole={onPress && 'button'}
      accessibilityLabel={spoken}
      accessibilityHint={hint}
      disabled={!onPress}
      onPress={onPress}
      style={({ pressed }) => [
        styles.row,
        { borderBottomColor: colors.border },
        pressed && styles.pressed,
      ]}
    >
      {badge !== undefined && (
        <View style={[styles.badge, { backgroundColor: colors.surface }]}>
          <AppText
            variant="small"
            tone="accent"
            numberOfLines={1}
            adjustsFontSizeToFit
            allowFontScaling={false}
            style={styles.letters}
          >
            {badge.slice(0, BADGE_LETTERS)}
          </AppText>
        </View>
      )}
      <View style={styles.main}>
        <AppText variant="strong" numberOfLines={value === undefined ? 2 : 1}>
          {title}
        </AppText>
        {detail !== undefined && (
          <AppText variant="small" tone="muted" numberOfLines={2}>
            {detail}
          </AppText>
        )}
        {notes.map((note, index) => (
          <AppText key={index} variant="small" tone="muted">
            {note}
          </AppText>
        ))}
      </View>
      {trailing}
      {value !== undefined && (
        <View style={styles.values}>
          <AppText variant="strong">{value}</AppText>
          {valueDetail !== undefined && (
            <AppText variant="small" tone={valueTone}>
              {valueDetail}
            </AppText>
          )}
        </View>
      )}
      {onPress && <SymbolView name="chevron.right" size={13} tintColor={colors.muted} />}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    minHeight: 72,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  pressed: { opacity: 0.6 },
  badge: {
    width: 46,
    height: 46,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.pill,
  },
  letters: { fontSize: 12, fontWeight: '700', paddingHorizontal: space.xs },
  main: { flex: 1, gap: 2 },
  values: { alignItems: 'flex-end', flexShrink: 0, maxWidth: '50%' },
});
