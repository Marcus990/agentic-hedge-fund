import { Pressable, StyleSheet, View } from 'react-native';

import type { DialView } from '@/api';
import { AppText } from '@/components';
import { radius, space, TOUCH_TARGET, useColors } from '@/theme';

type Level = DialView['level'];

const LEVELS: readonly Level[] = ['off', 'low', 'normal', 'high'];
export const LEVEL_WORDS: Record<Level, string> = {
  off: 'Off',
  low: 'Low',
  normal: 'Normal',
  high: 'High',
};

interface LevelPickerProps {
  /** What the level is for, read aloud with each choice. */
  title: string;
  dial: DialView;
  isDisabled: boolean;
  onChoose: (level: Level) => void;
}

/** Four choices side by side, with a dot on the one that studies suggest. */
export function LevelPicker({ title, dial, isDisabled, onChoose }: LevelPickerProps) {
  const colors = useColors();
  const levels = LEVELS.filter((level) => level !== 'off' || dial.can_turn_off);
  return (
    <View accessibilityRole="radiogroup" style={[styles.bar, { backgroundColor: colors.surface }]}>
      {levels.map((level) => {
        const isChosen = level === dial.level;
        const isDefault = level === dial.default;
        const ink = isChosen ? colors.background : colors.muted;
        return (
          <Pressable
            key={level}
            accessibilityRole="radio"
            accessibilityLabel={`${title}: ${LEVEL_WORDS[level]}${isDefault ? ', suggested' : ''}`}
            accessibilityState={{ checked: isChosen, disabled: isDisabled }}
            disabled={isDisabled}
            onPress={() => !isChosen && onChoose(level)}
            style={({ pressed }) => [
              styles.choice,
              isChosen && { backgroundColor: colors.text },
              pressed && styles.pressed,
            ]}
          >
            <AppText variant="small" numberOfLines={1} style={{ color: ink }}>
              {LEVEL_WORDS[level]}
            </AppText>
            <View style={[styles.dot, isDefault && { backgroundColor: ink }]} />
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', borderRadius: radius.control, padding: space.xs },
  choice: {
    flex: 1,
    minHeight: TOUCH_TARGET - space.sm,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 2,
    borderRadius: radius.control - space.xs,
  },
  dot: { width: 4, height: 4, borderRadius: 2 },
  pressed: { opacity: 0.6 },
});
