import { StyleSheet, Text, type TextProps } from 'react-native';

import { FONT, useColors, type Colors } from '@/theme';

type Variant = 'display' | 'title' | 'heading' | 'body' | 'strong' | 'small';
type Tone = Extract<keyof Colors, 'text' | 'muted' | 'accent' | 'gain' | 'caution' | 'danger'>;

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
  display: {
    fontFamily: FONT,
    fontSize: 46,
    lineHeight: 54,
    fontWeight: '600',
    letterSpacing: -1.6,
    fontVariant: ['tabular-nums'],
  },
  title: {
    fontFamily: FONT,
    fontSize: 30,
    lineHeight: 36,
    fontWeight: '600',
    letterSpacing: -0.7,
  },
  heading: {
    fontFamily: FONT,
    fontSize: 20,
    lineHeight: 26,
    fontWeight: '600',
    letterSpacing: -0.3,
  },
  body: { fontFamily: FONT, fontSize: 16, lineHeight: 23, fontWeight: '400' },
  strong: {
    fontFamily: FONT,
    fontSize: 16,
    lineHeight: 23,
    fontWeight: '600',
    fontVariant: ['tabular-nums'],
  },
  small: { fontFamily: FONT, fontSize: 14, lineHeight: 20, fontWeight: '500' },
});
