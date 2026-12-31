import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { radius, space, useColors } from '@/theme';

import { AppText } from './AppText';

interface NoticeProps {
  tone: 'info' | 'caution' | 'danger';
  /** Always says what the colour says, so nobody has to rely on the colour. */
  title: string;
  children?: ReactNode;
}

export function Notice({ tone, title, children }: NoticeProps) {
  const colors = useColors();
  const look = {
    info: { fill: colors.surface, edge: colors.border, title: 'text' },
    caution: { fill: colors.cautionSurface, edge: colors.caution, title: 'caution' },
    danger: { fill: colors.dangerSurface, edge: colors.danger, title: 'danger' },
  } as const;
  const { fill, edge, title: titleTone } = look[tone];
  return (
    <View
      accessibilityLiveRegion="polite"
      style={[styles.notice, { backgroundColor: fill, borderColor: edge }]}
    >
      <AppText variant="strong" tone={titleTone}>
        {title}
      </AppText>
      {typeof children === 'string' ? <AppText>{children}</AppText> : children}
    </View>
  );
}

const styles = StyleSheet.create({
  notice: { padding: space.md, gap: space.xs, borderRadius: radius.card, borderWidth: 1 },
});
