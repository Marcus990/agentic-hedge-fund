import { useFocusEffect } from 'expo-router';
import { useCallback } from 'react';
import { AppState } from 'react-native';

/** Repeats `refresh` while the screen is in front and the app is open. */
export function usePolling(refresh: () => void, everyMs: number) {
  useFocusEffect(
    useCallback(() => {
      const timer = setInterval(() => {
        if (AppState.currentState !== 'background') refresh();
      }, everyMs);
      return () => clearInterval(timer);
    }, [everyMs, refresh]),
  );
}
