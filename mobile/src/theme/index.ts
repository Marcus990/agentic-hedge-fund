import { useColorScheme } from 'react-native';

import { darkColors, lightColors, type Colors } from './colors';

export type { Colors };

export const space = { xs: 4, sm: 8, md: 16, lg: 24, xl: 32 } as const;
export const radius = { control: 12, card: 16 } as const;

/** Apple's smallest comfortable touch target is 44 points. */
export const TOUCH_TARGET = 48;

export function useColors(): Colors {
  return useColorScheme() === 'dark' ? darkColors : lightColors;
}
