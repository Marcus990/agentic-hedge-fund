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

type Loaded<T> = Omit<Resource<T>, 'isRefreshing' | 'refresh'> & { load: () => Promise<T> };

const NOTHING = { data: null, loadedAt: null, error: null };

/**
 * Loads something from the Mac when its screen appears and when the app returns.
 * `load` must be stable, for example from `useCallback`.
 */
export function useResource<T>(load: () => Promise<T>): Resource<T> {
  const [stored, setState] = useState<Loaded<T>>({ ...NOTHING, load });
  // Data from another `load`, such as another account's, must never show as this one's.
  const state = stored.load === load ? stored : { ...NOTHING, load };
  const [isRefreshing, setIsRefreshing] = useState(false);
  // Answers can arrive out of order. Only the latest request may change the screen.
  const latest = useRef(0);

  const refresh = useCallback(() => {
    const request = (latest.current += 1);
    const isLatest = () => request === latest.current;
    setIsRefreshing(true);
    load()
      .then(
        (data) => isLatest() && setState({ data, loadedAt: new Date(), error: null, load }),
        (reason: unknown) =>
          isLatest() &&
          setState((current) => ({
            ...(current.load === load ? current : { ...NOTHING, load }),
            error: asApiError(reason),
          })),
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

  const { data, loadedAt, error } = state;
  return { data, loadedAt, error, isRefreshing, refresh };
}
