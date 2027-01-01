import { Stack } from 'expo-router';

import { PrivacyShield } from '@/components';
import { services } from '@/services';
import { SessionProvider, useSession } from '@/session';
import { useColors } from '@/theme';

/** The screen shows its own title, so the bar holds only the way back. */
const DETAIL = { headerShown: true, title: '', headerBackTitle: 'Back' };

export default function RootLayout() {
  return (
    <SessionProvider services={services}>
      <Navigator />
      <PrivacyShield />
    </SessionProvider>
  );
}

function Navigator() {
  const colors = useColors();
  const { state } = useSession();
  if (state.status === 'loading') return null;
  const isPaired = state.status === 'paired';
  return (
    <Stack
      screenOptions={{
        headerShown: false,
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
        <Stack.Screen name="research" options={DETAIL} />
        <Stack.Screen name="preferences" options={DETAIL} />
      </Stack.Protected>
      <Stack.Protected guard={!isPaired}>
        <Stack.Screen name="pair" />
      </Stack.Protected>
    </Stack>
  );
}
