import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { FONT, radius, space, TOUCH_TARGET, useColors } from '@/theme';

import { AppText } from './AppText';

interface TextFieldProps extends Omit<TextInputProps, 'style'> {
  label: string;
  help?: string;
  error?: string | undefined;
}

export function TextField({ label, help, error, ...input }: TextFieldProps) {
  const colors = useColors();
  return (
    <View style={styles.field}>
      <AppText variant="strong">{label}</AppText>
      <TextInput
        accessibilityLabel={label}
        accessibilityHint={error ?? help}
        placeholderTextColor={colors.muted}
        autoCorrect={false}
        style={[
          styles.input,
          {
            color: colors.text,
            backgroundColor: colors.background,
            borderColor: error === undefined ? colors.muted : colors.danger,
          },
        ]}
        {...input}
      />
      {error !== undefined && (
        <AppText variant="small" tone="danger">
          {error}
        </AppText>
      )}
      {help !== undefined && (
        <AppText variant="small" tone="muted">
          {help}
        </AppText>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: space.xs },
  input: {
    minHeight: TOUCH_TARGET,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    fontFamily: FONT,
    fontSize: 16,
    borderRadius: radius.control,
    borderWidth: 1,
  },
});
