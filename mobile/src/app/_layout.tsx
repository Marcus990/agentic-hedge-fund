import { Stack } from 'expo-router';

import { services } from '@/services';
import { SessionProvider, useSession } from '@/session';
import { useColors } from '@/theme';

export default function RootLayout() {
  return (
    <SessionProvider services={services}>
      <Navigator />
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
        contentStyle: { backgroundColor: colors.background },
      }}
    >
      <Stack.Protected guard={isPaired}>
        <Stack.Screen name="index" />
      </Stack.Protected>
      <Stack.Protected guard={!isPaired}>
        <Stack.Screen name="pair" />
      </Stack.Protected>
    </Stack>
  );
}
