import { Stack } from 'expo-router';
import { useColorScheme } from 'react-native';

import { AccountProvider } from '@/accounts';
import { PrivacyShield } from '@/components';
import { services } from '@/services';
import { SessionProvider, useSession } from '@/session';
import { useColors } from '@/theme';

/** The screen shows its own title, so the bar holds only the way back. */
const DETAIL = {
  headerShown: true,
  title: '',
  headerBackButtonDisplayMode: 'minimal',
} as const;

export default function RootLayout() {
  return (
    <SessionProvider services={services}>
      <AccountProvider saved={services.chosenAccount}>
        <Navigator />
      </AccountProvider>
      <PrivacyShield />
    </SessionProvider>
  );
}

function Navigator() {
  const colors = useColors();
  const isDark = useColorScheme() === 'dark';
  const { state } = useSession();
  if (state.status === 'loading') return null;
  const isPaired = state.status === 'paired';
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        // Below a header, iOS keeps the clock black on a dark page unless it is told.
        statusBarStyle: isDark ? 'light' : 'dark',
        headerTintColor: colors.accent,
        headerStyle: { backgroundColor: colors.background },
        headerShadowVisible: false,
        contentStyle: { backgroundColor: colors.background },
      }}
    >
      <Stack.Protected guard={isPaired}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="idea/[id]" options={DETAIL} />
        <Stack.Screen name="order/[id]" options={DETAIL} />
        <Stack.Screen name="position/[symbol]" options={DETAIL} />
        <Stack.Screen name="sell/[symbol]" options={DETAIL} />
        <Stack.Screen name="company/[symbol]" options={DETAIL} />
        <Stack.Screen name="holding/[symbol]" options={DETAIL} />
        <Stack.Screen name="accounts" options={DETAIL} />
        <Stack.Screen name="account/[id]" options={DETAIL} />
        <Stack.Screen name="add-account" options={DETAIL} />
        <Stack.Screen name="agent/[agent]" options={DETAIL} />
        <Stack.Screen name="source/[source]" options={DETAIL} />
        <Stack.Screen name="results" options={DETAIL} />
        <Stack.Screen name="models" options={DETAIL} />
        <Stack.Screen name="influence" options={DETAIL} />
        <Stack.Screen name="settings" options={DETAIL} />
        <Stack.Screen name="preferences" options={DETAIL} />
      </Stack.Protected>
      <Stack.Protected guard={!isPaired}>
        <Stack.Screen name="pair" />
      </Stack.Protected>
    </Stack>
  );
}
