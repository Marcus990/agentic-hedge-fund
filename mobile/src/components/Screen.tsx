import type { ReactNode } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import { useAccount } from '@/accounts';
import type { Account } from '@/api';
import { space, useColors } from '@/theme';

import { AppText } from './AppText';
import { MoneyLabel } from './MoneyLabel';

interface ScreenProps {
  /** Left out only by a screen that opens with its own heading. */
  title?: string;
  /** One control at the top right. */
  action?: ReactNode;
  /**
   * For a screen about one order, which may belong to another account. `null` is for a
   * screen that is not about the money of any one account.
   */
  mode?: Account['mode'] | null | undefined;
  children: ReactNode;
  isRefreshing?: boolean;
  onRefresh?: () => void;
}

/** The frame of every screen: scrolling, safe areas, the title and whose money it is. */
export function Screen({
  title,
  action,
  mode,
  children,
  isRefreshing = false,
  onRefresh,
}: ScreenProps) {
  const colors = useColors();
  const { account } = useAccount();
  const label = mode === undefined ? account.mode : mode;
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
      {(label !== null || action !== undefined) && (
        <View style={styles.top}>
          {label === null ? <View /> : <MoneyLabel mode={label} />}
          {action}
        </View>
      )}
      {title !== undefined && <AppText variant="title">{title}</AppText>}
      {children}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  content: { padding: space.md, paddingBottom: space.xl, gap: space.md },
});
