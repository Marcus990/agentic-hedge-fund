import { Decimal } from 'decimal.js';

/** Shown instead of a value that cannot be read. A wrong number would be worse. */
export const NOT_AVAILABLE = 'not available';

const dateTimeFormat = new Intl.DateTimeFormat('en-CA', {
  weekday: 'short',
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  hour12: true,
  timeZoneName: 'short',
});
// A plain date has no time zone. Reading it as local time could show the day before.
const dateFormat = new Intl.DateTimeFormat('en-CA', {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
});

/** Every digit of a price. Dollars are marked, because the owner may think in another one. */
export function money(text: string, currency = 'USD'): string {
  const value = read(text);
  if (value === null) return NOT_AVAILABLE;
  return `${value.isNegative() ? '−' : ''}${mark(currency)}${amount(value)}`;
}

/** What something is worth, to the cent. Use `money` for the price of one share. */
export function worth(text: string, currency = 'USD'): string {
  return money(toCents(text), currency);
}

/** Words instead of colour or a bare sign, so a loss is never only a red number. */
export function gain(text: string, currency = 'USD'): string {
  const value = read(toCents(text));
  if (value === null) return NOT_AVAILABLE;
  if (value.isZero()) return 'No gain or loss';
  return `${value.isNegative() ? 'Down' : 'Up'} ${mark(currency)}${amount(value)}`;
}

export function shares(text: string): string {
  return `${quantity(text)} ${text === '1' ? 'share' : 'shares'}`;
}

/** A fraction such as `0.045` as `4.5%`. */
export function percent(text: string): string {
  const value = read(text);
  return value === null
    ? NOT_AVAILABLE
    : `${value.times(100).toDecimalPlaces(1).toFixed()}%`.replace('-', '−');
}

export function quantity(text: string): string {
  const value = read(text);
  return value === null ? NOT_AVAILABLE : group(value.toFixed());
}

export function dateTime(iso: string): string {
  return dateTimeFormat.format(new Date(iso));
}

export function date(iso: string): string {
  return dateFormat.format(new Date(iso));
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${group(String(count))} ${count === 1 ? one : many}`;
}

const MARKS: Record<string, string> = { USD: 'US$', CAD: 'CA$' };

function mark(currency: string): string {
  return MARKS[currency] ?? `${currency} `;
}

function toCents(text: string): string {
  return read(text)?.toDecimalPlaces(2).toFixed() ?? text;
}

/** Cents at least, and every digit of a price that has more. */
function amount(value: Decimal): string {
  return group(value.abs().toFixed(Math.max(2, value.decimalPlaces())));
}

function group(digits: string): string {
  const [whole = '', fraction] = digits.split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ',');
  return fraction === undefined ? grouped : `${grouped}.${fraction}`;
}

function read(text: string): Decimal | null {
  return /^-?\d+(\.\d+)?$/.test(text) ? new Decimal(text) : null;
}

const UNITS = [
  [1e12, 'T'],
  [1e9, 'B'],
  [1e6, 'M'],
  [1e3, 'K'],
] as const;

/** Large company figures, such as `$1.24B`. Too rough for the owner's own money. */
export function shortMoney(amount: number): string {
  const rounded = Number(Math.abs(amount).toPrecision(3));
  const [size, unit] = UNITS.find(([least]) => rounded >= least) ?? [1, ''];
  return `${amount < 0 ? '−' : ''}$${Number((rounded / size).toPrecision(3))}${unit}`;
}
