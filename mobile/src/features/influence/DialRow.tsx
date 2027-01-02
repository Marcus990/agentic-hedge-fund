import { StyleSheet, View } from 'react-native';

import type { DialView } from '@/api';
import { AppText, Disclosure, WebLink } from '@/components';
import { space } from '@/theme';

import { LEVEL_WORDS, LevelPicker } from './LevelPicker';

interface DialRowProps {
  title: string;
  /** What it does, in one sentence. */
  about: string;
  dial: DialView;
  isDisabled: boolean;
  onChoose: (level: DialView['level']) => void;
}

/** One level to set. The reason for the suggested one is a tap away. */
export function DialRow({ title, about, dial, isDisabled, onChoose }: DialRowProps) {
  const { study } = dial;
  return (
    <View style={styles.row}>
      <Disclosure title={title} hasDivider={false}>
        {about !== '' && <AppText>{about}</AppText>}
        <AppText tone="muted">
          {LEVEL_WORDS[dial.default]} is suggested. {dial.why}
        </AppText>
        {study !== null && <WebLink label="Open the study" url={study} />}
      </Disclosure>
      <LevelPicker title={title} dial={dial} isDisabled={isDisabled} onChoose={onChoose} />
    </View>
  );
}

const styles = StyleSheet.create({
  row: { gap: space.xs, paddingBottom: space.sm },
});
