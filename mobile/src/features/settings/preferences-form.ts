import { Decimal } from 'decimal.js';

import type { PreferencesContentOutput } from '@/api';

type LimitName = keyof PreferencesContentOutput['limits'];
export type FieldName =
  'horizon_years' | 'excluded_symbols' | 'excluded_sectors' | `limits.${LimitName}`;

export type FormValues = Record<FieldName, string>;
export type FormErrors = Partial<Record<FieldName, string>>;

interface Field {
  name: FieldName;
  kind: 'percent' | 'money' | 'count' | 'symbols' | 'words';
  help: string;
  max?: number;
}

/** In the order in which they are shown. Labels are in `features/labels`. */
export const FIELDS: readonly Field[] = [
  {
    name: 'horizon_years',
    kind: 'count',
    max: 80,
    help: 'Stocks can stay down for years, so a short time allows fewer picks.',
  },
  {
    name: 'limits.max_pick_sleeve',
    kind: 'percent',
    help: 'Per cent of the account that all picks together may use. The rest stays in index funds.',
  },
  { name: 'limits.max_position', kind: 'percent', help: 'Per cent of the account.' },
  { name: 'limits.max_sector', kind: 'percent', help: 'Per cent of the account.' },
  {
    name: 'limits.min_order_value',
    kind: 'money',
    help: 'In US dollars. Fees eat up too much of a very small order.',
  },
  { name: 'limits.warn_trades_per_week', kind: 'count', help: 'You are warned at this number.' },
  { name: 'limits.max_trades_per_week', kind: 'count', help: 'Buying pauses at this number.' },
  { name: 'limits.max_trades_per_year', kind: 'count', help: 'Buying pauses at this number.' },
  {
    name: 'limits.warn_sell_within_days',
    kind: 'count',
    help: 'You are warned about selling sooner than this.',
  },
  { name: 'excluded_symbols', kind: 'symbols', help: 'Ticker symbols with commas between them.' },
  { name: 'excluded_sectors', kind: 'words', help: 'Names with commas between them.' },
];

const SYMBOL = /^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$/;
const NUMBER = /^\d+(\.\d+)?$/;

export function toForm(preferences: PreferencesContentOutput): FormValues {
  const values = FIELDS.map(({ name, kind }) => {
    const value = read(preferences, name);
    if (Array.isArray(value)) return [name, value.join(', ')];
    return [name, kind === 'percent' ? new Decimal(value).times(100).toFixed() : String(value)];
  });
  return Object.fromEntries(values) as FormValues;
}

export type ParsedForm =
  { ok: true; preferences: PreferencesContentOutput } | { ok: false; errors: FormErrors };

/** Reads every field or none. The Mac checks everything again. */
export function parseForm(form: FormValues): ParsedForm {
  const errors: FormErrors = {};
  const parsed = new Map<FieldName, string | number | string[]>();
  for (const field of FIELDS) {
    const result = parseField(field, form[field.name].trim());
    if (result.error === null) parsed.set(field.name, result.value);
    else errors[field.name] = result.error;
  }
  const [warning, limit] = [
    parsed.get('limits.warn_trades_per_week'),
    parsed.get('limits.max_trades_per_week'),
  ];
  if (typeof warning === 'number' && typeof limit === 'number' && warning > limit) {
    errors['limits.warn_trades_per_week'] = 'The warning cannot be above the most trades a week.';
  }
  if (Object.keys(errors).length > 0) return { ok: false, errors };

  const preferences: Record<string, unknown> = {};
  const limits: Record<string, unknown> = {};
  parsed.forEach((value, name) => {
    if (name.startsWith('limits.')) limits[name.slice('limits.'.length)] = value;
    else preferences[name] = value;
  });
  return { ok: true, preferences: { ...preferences, limits } as PreferencesContentOutput };
}

type FieldResult =
  { error: null; value: string | number | string[] } | { error: string; value?: never };

function parseField({ kind, max }: Field, text: string): FieldResult {
  switch (kind) {
    case 'count': {
      if (!/^\d{1,6}$/.test(text)) return { error: 'Enter a whole number.' };
      const value = Number(text);
      if (max !== undefined && value > max) return { error: `Enter ${max} or less.` };
      return { error: null, value };
    }
    case 'percent': {
      if (!NUMBER.test(text) || new Decimal(text).gt(100)) {
        return { error: 'Enter a number from 0 to 100, with a point for decimals.' };
      }
      return { error: null, value: new Decimal(text).div(100).toFixed() };
    }
    case 'money':
      if (!NUMBER.test(text)) return { error: 'Enter an amount such as 400, without commas.' };
      return { error: null, value: new Decimal(text).toFixed() };
    case 'symbols': {
      const symbols = split(text.toUpperCase());
      const wrong = symbols.find((symbol) => !SYMBOL.test(symbol));
      if (wrong !== undefined) return { error: `“${wrong}” is not a ticker symbol.` };
      return { error: null, value: symbols };
    }
    case 'words':
      return { error: null, value: split(text) };
  }
}

function split(text: string): string[] {
  const items = text.split(',').map((item) => item.trim());
  return [...new Set(items.filter((item) => item !== ''))].sort();
}

function read(preferences: PreferencesContentOutput, name: FieldName) {
  if (name === 'horizon_years') return preferences.horizon_years;
  if (name === 'excluded_symbols' || name === 'excluded_sectors') return preferences[name];
  return preferences.limits[name.slice('limits.'.length) as LimitName];
}
