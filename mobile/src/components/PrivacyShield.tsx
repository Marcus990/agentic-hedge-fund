import { useEffect, useState } from 'react';
import { AppState, StyleSheet, View } from 'react-native';

import { useSession } from '@/session';
import { useColors } from '@/theme';

/**
 * Covers the app while it is not in front. iOS saves a picture of each app for the
 * app switcher, and that picture should not show the account.
 *
 * Face ID also makes the app inactive. The order stays visible then, because the
 * person must be able to see what they are confirming.
 */
export function PrivacyShield() {
  const { isAuthenticating } = useSession();
  const { background } = useColors();
  const [isInFront, setIsInFront] = useState(true);
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (next) =>
      setIsInFront(next === 'active'),
    );
    return () => subscription.remove();
  }, []);
  if (isInFront || isAuthenticating) return null;
  return (
    <View
      testID="privacy-shield"
      style={[StyleSheet.absoluteFill, { backgroundColor: background }]}
    />
  );
}
