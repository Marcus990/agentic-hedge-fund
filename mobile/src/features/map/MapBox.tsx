import { SymbolView, type SFSymbol } from 'expo-symbols';
import { Pressable, StyleSheet, View } from 'react-native';

import type { ActivityState } from '@/api';
import { AppText } from '@/components';
import { useColors, type Colors } from '@/theme';

import type { MapNode, TeamMap } from './layout';

/** In words as well, because a colour alone says nothing to some people. */
export const STATE_WORDS: Record<ActivityState, string> = {
  waiting: 'waiting for its turn',
  working: 'working now',
  done: 'done',
  failed: 'had a problem',
  idle: 'had nothing to do',
};

const STATE_COLORS: Record<ActivityState, keyof Colors> = {
  waiting: 'muted',
  working: 'flow',
  done: 'gain',
  failed: 'danger',
  idle: 'raised',
};

interface MapBoxProps {
  node: MapNode;
  box: TeamMap['box'];
  title: string;
  /** Read aloud, with more room than the box has. */
  name: string;
  symbol: SFSymbol;
  /** One short line, such as how many answers were given. */
  note?: string | undefined;
  /** The box that the person is reading about. */
  isSelected?: boolean;
  onPress: () => void;
}

export function MapBox({
  node,
  box,
  title,
  name,
  symbol,
  note,
  isSelected = false,
  onPress,
}: MapBoxProps) {
  const colors = useColors();
  const { state, center } = node;
  const isWorking = state === 'working';
  const isQuiet = state === 'idle' || state === 'waiting';
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: isSelected }}
      accessibilityLabel={[name, STATE_WORDS[state], note].filter(Boolean).join(', ')}
      onPress={onPress}
      hitSlop={6}
      style={({ pressed }) => [
        styles.box,
        {
          width: box.width,
          height: box.height,
          left: center.x - box.width / 2,
          top: center.y - box.height / 2,
          backgroundColor: colors.surface,
          borderColor: isWorking ? colors.flow : colors.border,
        },
        isSelected && { borderColor: colors.accent, borderWidth: 2 },
        isWorking && [styles.glow, { shadowColor: colors.flow }],
        pressed && styles.pressed,
      ]}
    >
      <SymbolView name={symbol} size={15} tintColor={isQuiet ? colors.muted : colors.text} />
      <View style={styles.text}>
        <AppText
          // A single word shrinks instead of breaking in the middle.
          numberOfLines={title.includes(' ') ? 2 : 1}
          adjustsFontSizeToFit
          maxFontSizeMultiplier={1.15}
          tone={isQuiet ? 'muted' : 'text'}
          style={styles.title}
        >
          {title}
        </AppText>
        {note !== undefined && (
          <AppText numberOfLines={1} maxFontSizeMultiplier={1.15} tone="muted" style={styles.note}>
            {note}
          </AppText>
        )}
      </View>
      <View style={[styles.state, { backgroundColor: colors[STATE_COLORS[state]] }]} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  box: {
    position: 'absolute',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 8,
    borderRadius: 12,
    borderWidth: 1,
  },
  glow: { shadowOpacity: 0.7, shadowRadius: 10, shadowOffset: { width: 0, height: 0 } },
  pressed: { opacity: 0.6 },
  text: { flex: 1 },
  title: { fontSize: 12, lineHeight: 13, fontWeight: '600' },
  note: { fontSize: 10, lineHeight: 12, fontWeight: '500' },
  state: { position: 'absolute', top: 5, right: 5, width: 6, height: 6, borderRadius: 3 },
});
