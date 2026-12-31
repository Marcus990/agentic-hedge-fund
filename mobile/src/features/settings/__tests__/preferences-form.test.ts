import { settingLabel } from '@/features/labels';
import { preferences } from '@/testing/fixtures';

import { FIELDS, parseForm, toForm, type FieldName } from '../preferences-form';

const form = toForm(preferences);

test('covers every setting that the Mac sends, with a label', () => {
  const { limits, ...rest } = preferences;
  const names = [...Object.keys(rest), ...Object.keys(limits).map((name) => `limits.${name}`)];
  expect(FIELDS.map(({ name }) => name).sort()).toEqual(names.sort());
  names.forEach((name) => expect(settingLabel(name)).not.toBe(name));
});

test('shows fractions as per cent and reads everything back unchanged', () => {
  expect(form['limits.max_position']).toBe('5');
  expect(parseForm(form)).toEqual({ ok: true, preferences });
});

test('keeps exact decimals', () => {
  const parsed = parseForm({ ...form, 'limits.max_position': '4.35' });
  expect(parsed.ok && parsed.preferences.limits.max_position).toBe('0.0435');
});

test('tidies lists', () => {
  const parsed = parseForm({ ...form, excluded_symbols: ' brk.b, acme,,ACME ' });
  expect(parsed.ok && parsed.preferences.excluded_symbols).toEqual(['ACME', 'BRK.B']);
});

test.each<[FieldName, string]>([
  ['horizon_years', '81'],
  ['horizon_years', '2.5'],
  ['limits.max_position', '101'],
  ['limits.max_position', '4,5'],
  ['limits.max_position', '-1'],
  ['limits.max_position', ''],
  ['limits.min_order_value', '1,000'],
  ['limits.max_trades_per_week', ''],
  ['limits.warn_trades_per_week', '6'],
  ['excluded_symbols', 'ACME, not a symbol'],
])('refuses %s = "%s" and names the field', (name, text) => {
  const parsed = parseForm({ ...form, [name]: text });
  expect(parsed.ok).toBe(false);
  expect(!parsed.ok && Object.keys(parsed.errors)).toEqual([name]);
});
