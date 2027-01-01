import { darkColors, lightColors, type Colors } from '../colors';
import { contrastRatio } from './contrast';

const READABLE = 4.5;
const TEXT_ON: [keyof Colors, keyof Colors][] = [
  ['text', 'background'],
  ['text', 'surface'],
  ['text', 'cautionSurface'],
  ['text', 'dangerSurface'],
  ['text', 'raised'],
  ['muted', 'background'],
  ['muted', 'surface'],
  ['muted', 'raised'],
  ['accent', 'background'],
  ['accent', 'surface'],
  ['accent', 'raised'],
  ['flow', 'background'],
  ['flow', 'surface'],
  ['gain', 'background'],
  ['gain', 'surface'],
  ['onAccent', 'accent'],
  ['caution', 'cautionSurface'],
  ['danger', 'dangerSurface'],
  ['danger', 'background'],
  ['danger', 'surface'],
  ['onDanger', 'danger'],
];

test('the ratio matches the WCAG extremes', () => {
  expect(contrastRatio('#000000', '#FFFFFF')).toBeCloseTo(21);
  expect(contrastRatio('#777777', '#777777')).toBe(1);
});

describe.each([
  ['light', lightColors],
  ['dark', darkColors],
])('%s mode', (_, colors) => {
  test.each(TEXT_ON)('%s is readable on %s', (text, behind) => {
    expect(contrastRatio(colors[text], colors[behind])).toBeGreaterThanOrEqual(READABLE);
  });
});
