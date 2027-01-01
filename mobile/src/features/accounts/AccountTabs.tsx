import { router } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { useEffect } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { useAccount } from '@/accounts';
import { AppText } from '@/components';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';
import { radius, space, TOUCH_TARGET, useColors } from '@/theme';

/** Every account one tap away, real ones first, and the page that manages them. */
export function AccountTabs() {
  const colors = useColors();
  const { client } = usePairedSession();
  const { account: chosen, choose, sync } = useAccount();
  const { data } = useResource(client.accounts);
  useEffect(() => {
    if (data !== null) sync(data);
  }, [data, sync]);
  // A problem with the Mac is already on the page, and the shown account still works.
  const accounts = realFirst(data ?? [chosen]);
  return (
    <View style={styles.bar}>
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={styles.scroll}
        contentContainerStyle={styles.tabs}
      >
        {accounts.map((account) => {
          const isChosen = account.id === chosen.id;
          const kind = account.mode === 'live' ? 'real money' : 'practice';
          return (
            <Pressable
              key={account.id}
              accessibilityRole="tab"
              accessibilityLabel={`${account.name}, ${kind}`}
              accessibilityState={{ selected: isChosen }}
              onPress={() => choose(account)}
              style={({ pressed }) => [
                styles.tab,
                { backgroundColor: isChosen ? colors.text : colors.surface },
                pressed && styles.pressed,
              ]}
            >
              <AppText
                variant="strong"
                numberOfLines={1}
                style={{ color: isChosen ? colors.background : colors.muted }}
              >
                {account.name}
              </AppText>
            </Pressable>
          );
        })}
      </ScrollView>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="All accounts"
        onPress={() => router.push('/accounts')}
        style={({ pressed }) => [
          styles.all,
          { backgroundColor: colors.surface },
          pressed && styles.pressed,
        ]}
      >
        <SymbolView name="square.grid.2x2.fill" size={17} tintColor={colors.text} />
      </Pressable>
    </View>
  );
}

function realFirst<T extends { mode: string }>(accounts: readonly T[]): T[] {
  const isReal = ({ mode }: T) => mode === 'live';
  return [...accounts.filter(isReal), ...accounts.filter((account) => !isReal(account))];
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  scroll: { flex: 1 },
  tabs: { gap: space.sm },
  tab: {
    minHeight: TOUCH_TARGET,
    maxWidth: 220,
    justifyContent: 'center',
    paddingHorizontal: 18,
    borderRadius: radius.pill,
  },
  all: {
    width: TOUCH_TARGET,
    height: TOUCH_TARGET,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.pill,
  },
  pressed: { opacity: 0.6 },
});
