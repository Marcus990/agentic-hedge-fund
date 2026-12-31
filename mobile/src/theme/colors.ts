/** Named by role, so a screen never picks a raw colour and both modes stay in step. */
export interface Colors {
  background: string;
  surface: string;
  text: string;
  muted: string;
  border: string;
  accent: string;
  onAccent: string;
  caution: string;
  cautionSurface: string;
  danger: string;
  dangerSurface: string;
  onDanger: string;
}

export const lightColors: Colors = {
  background: '#F5F6F4',
  surface: '#FFFFFF',
  text: '#1B2321',
  muted: '#55615D',
  border: '#D5DBD8',
  accent: '#1F5F56',
  onAccent: '#FFFFFF',
  caution: '#744700',
  cautionSurface: '#FBF1DF',
  danger: '#972929',
  dangerSurface: '#FBEAE8',
  onDanger: '#FFFFFF',
};

export const darkColors: Colors = {
  background: '#101514',
  surface: '#1A2120',
  text: '#EDF2F0',
  muted: '#A6B3AE',
  border: '#35403D',
  accent: '#7CC9BA',
  onAccent: '#0B1F1B',
  caution: '#F0C277',
  cautionSurface: '#2E2413',
  danger: '#F2A7A0',
  dangerSurface: '#351D1B',
  onDanger: '#2B0F0D',
};
