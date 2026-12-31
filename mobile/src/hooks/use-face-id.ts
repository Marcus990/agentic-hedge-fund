import { useEffect, useState } from 'react';
import { AppState } from 'react-native';

import { useSession } from '@/session';

/** Checked again whenever the app returns, because it is changed in the Settings app. */
export function useFaceIdIsAvailable(): boolean {
  const { vault } = useSession();
  const [isAvailable, setIsAvailable] = useState(() => vault.isAvailable());
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (next) => {
      if (next === 'active') setIsAvailable(vault.isAvailable());
    });
    return () => subscription.remove();
  }, [vault]);
  return isAvailable;
}
