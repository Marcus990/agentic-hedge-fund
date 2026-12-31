import { StyleSheet, Text, type TextProps } from 'react-native';

import { useColors, type Colors } from '@/theme';

type Variant = 'title' | 'heading' | 'body' | 'strong' | 'small';
type Tone = Extract<keyof Colors, 'text' | 'muted' | 'accent' | 'caution' | 'danger'>;

export interface AppTextProps extends TextProps {
  variant?: Variant;
  tone?: Tone;
}

/** All text goes through here. Sizes follow the phone's text size, without an upper limit. */
export function AppText({ variant = 'body', tone = 'text', style, ...rest }: AppTextProps) {
  const colors = useColors();
  const isHeading = variant === 'title' || variant === 'heading';
  return (
    <Text
      accessibilityRole={isHeading ? 'header' : undefined}
      style={[styles[variant], { color: colors[tone] }, style]}
      {...rest}
    />
  );
}

const styles = StyleSheet.create({
  title: { fontSize: 30, lineHeight: 37, fontWeight: '700' },
  heading: { fontSize: 19, lineHeight: 25, fontWeight: '600' },
  body: { fontSize: 16, lineHeight: 23 },
  strong: { fontSize: 16, lineHeight: 23, fontWeight: '600' },
  small: { fontSize: 14, lineHeight: 20 },
});
