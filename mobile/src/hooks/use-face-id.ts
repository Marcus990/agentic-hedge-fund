import { useEffect, useState } from 'react';
import { AppState } from 'react-native';

import { useSession } from '@/session';

/** Checked again whenever the app returns, because it is changed in the Settings app. */
export function useFaceIdIsAvailable(): boolean {
  const { faceIdIsAvailable } = useSession();
  const [isAvailable, setIsAvailable] = useState(faceIdIsAvailable);
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (next) => {
      if (next === 'active') setIsAvailable(faceIdIsAvailable());
    });
    return () => subscription.remove();
  }, [faceIdIsAvailable]);
  return isAvailable;
}
