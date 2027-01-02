import { Linking, StyleSheet, View } from 'react-native';

import type { DialView } from '@/api';
import { AppText, Disclosure } from '@/components';
import { space } from '@/theme';

import { LEVEL_WORDS, LevelPicker } from './LevelPicker';

interface DialRowProps {
  title: string;
  dial: DialView;
  isDisabled: boolean;
  onChoose: (level: DialView['level']) => void;
}

/** One level to set. The reason for the suggested one is a tap away. */
export function DialRow({ title, dial, isDisabled, onChoose }: DialRowProps) {
  const { study } = dial;
  return (
    <View style={styles.row}>
      <Disclosure title={title} hasDivider={false}>
        <AppText tone="muted">
          {LEVEL_WORDS[dial.default]} is suggested. {dial.why}
        </AppText>
        {study !== null && study.startsWith('https://') && (
          <AppText
            variant="small"
            tone="muted"
            accessibilityRole="link"
            style={styles.link}
            onPress={() => void Linking.openURL(study).catch(() => undefined)}
          >
            Open the study
          </AppText>
        )}
      </Disclosure>
      <LevelPicker title={title} dial={dial} isDisabled={isDisabled} onChoose={onChoose} />
    </View>
  );
}

const styles = StyleSheet.create({
  row: { gap: space.xs, paddingBottom: space.sm },
  link: { textDecorationLine: 'underline' },
});
