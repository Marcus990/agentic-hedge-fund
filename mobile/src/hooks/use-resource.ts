import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { asApiError, type ApiError } from '@/api';

export interface Resource<T> {
  /** The latest data, kept in memory only. It stays while a refresh fails. */
  data: T | null;
  /** When `data` arrived. */
  loadedAt: Date | null;
  /** Why the latest attempt failed, or null. */
  error: ApiError | null;
  isRefreshing: boolean;
  refresh: () => void;
}

/**
 * Loads something from the Mac when its screen appears and when the app returns.
 * `load` must be stable, for example from `useCallback`.
 */
export function useResource<T>(load: () => Promise<T>): Resource<T> {
  const [state, setState] = useState<Omit<Resource<T>, 'isRefreshing' | 'refresh'>>({
    data: null,
    loadedAt: null,
    error: null,
  });
  const [isRefreshing, setIsRefreshing] = useState(false);
  // Answers can arrive out of order. Only the latest request may change the screen.
  const latest = useRef(0);

  const refresh = useCallback(() => {
    const request = (latest.current += 1);
    const isLatest = () => request === latest.current;
    setIsRefreshing(true);
    load()
      .then(
        (data) => isLatest() && setState({ data, loadedAt: new Date(), error: null }),
        (reason: unknown) =>
          isLatest() && setState((current) => ({ ...current, error: asApiError(reason) })),
      )
      .finally(() => isLatest() && setIsRefreshing(false));
  }, [load]);

  // Only the screen in front loads anything, so hidden tabs stay quiet.
  useFocusEffect(
    useCallback(() => {
      refresh();
      const subscription = AppState.addEventListener('change', (next) => {
        if (next === 'active') refresh();
      });
      return () => subscription.remove();
    }, [refresh]),
  );

  return { ...state, isRefreshing, refresh };
}
