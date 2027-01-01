/** Named by role, so a screen never picks a raw colour and both modes stay in step. */
export interface Colors {
  background: string;
  surface: string;
  /** Controls and bars that sit on a surface. */
  raised: string;
  text: string;
  muted: string;
  border: string;
  accent: string;
  onAccent: string;
  /** Data on its way from a source to an agent. */
  flow: string;
  gain: string;
  caution: string;
  cautionSurface: string;
  /** Also the colour of a loss. */
  danger: string;
  dangerSurface: string;
  onDanger: string;
}

export const lightColors: Colors = {
  background: '#FFFFFF',
  surface: '#F4F5F7',
  raised: '#E8EAEF',
  text: '#101218',
  muted: '#5C626F',
  border: '#E4E6EB',
  accent: '#4A52D9',
  onAccent: '#FFFFFF',
  flow: '#0B7285',
  gain: '#15794B',
  caution: '#7A4A00',
  cautionSurface: '#FCF3E3',
  danger: '#C2352B',
  dangerSurface: '#FDEEEC',
  onDanger: '#FFFFFF',
};

export const darkColors: Colors = {
  background: '#0B0C0F',
  surface: '#16181D',
  raised: '#262931',
  text: '#F4F5F7',
  muted: '#9A9FAA',
  border: '#262931',
  accent: '#8B93FF',
  onAccent: '#0B0C0F',
  flow: '#4FD1E8',
  gain: '#4CC38A',
  caution: '#F2C078',
  cautionSurface: '#272014',
  danger: '#FF7A70',
  dangerSurface: '#2C1817',
  onDanger: '#0B0C0F',
};
