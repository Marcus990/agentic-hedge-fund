import type { ReactNode } from 'react';
import { RefreshControl, ScrollView, StyleSheet } from 'react-native';

import { space, useColors } from '@/theme';

import { AppText } from './AppText';
import { PaperLabel } from './PaperLabel';

interface ScreenProps {
  title: string;
  children: ReactNode;
  isRefreshing?: boolean;
  onRefresh?: () => void;
}

/** The frame of every screen: scrolling, safe areas, the title and the paper label. */
export function Screen({ title, children, isRefreshing = false, onRefresh }: ScreenProps) {
  const colors = useColors();
  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={styles.content}
      contentInsetAdjustmentBehavior="automatic"
      automaticallyAdjustKeyboardInsets
      keyboardShouldPersistTaps="handled"
      refreshControl={
        onRefresh && (
          <RefreshControl
            refreshing={isRefreshing}
            onRefresh={onRefresh}
            tintColor={colors.muted}
          />
        )
      }
    >
      <PaperLabel />
      <AppText variant="title">{title}</AppText>
      {children}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.md, paddingBottom: space.xl, gap: space.md },
});
