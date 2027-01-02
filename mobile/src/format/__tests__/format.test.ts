import {
  date,
  dateTime,
  gain,
  money,
  percent,
  plural,
  quantity,
  shares,
  shortMoney,
  worth,
} from '..';

test.each([
  ['0', 'US$0.00'],
  ['42.5', 'US$42.50'],
  ['1234567.891', 'US$1,234,567.891'],
  ['-15', '−US$15.00'],
  ['90071992547409931.01', 'US$90,071,992,547,409,931.01'],
  ['NaN', 'not available'],
  ['1e5', 'not available'],
  ['', 'not available'],
])('money %s', (text, shown) => expect(money(text)).toBe(shown));

test.each([
  ['12.3', 'Up US$12.30'],
  ['-12.3', 'Down US$12.30'],
  ['0', 'No gain or loss'],
  ['x', 'not available'],
])('gain %s', (text, shown) => expect(gain(text)).toBe(shown));

test.each([
  ['0.045', '4.5%'],
  ['1', '100%'],
  ['-0.0312', '−3.1%'],
  ['x', 'not available'],
])('percent %s', (text, shown) => expect(percent(text)).toBe(shown));

test('quantity keeps fractions of a share', () => {
  expect(quantity('1500.25')).toBe('1,500.25');
  expect(quantity('x')).toBe('not available');
});

test('times are local and name their zone', () => {
  expect(dateTime('2026-01-05T21:00:00Z')).toMatch(/Mon.*Jan.*5.*4:00\sp\.m\.\sEST/);
});

test('a plain date does not move to the day before', () => {
  expect(date('2026-07-01')).toMatch(/Jul.*1.*2026/);
});

test('plural', () => {
  expect([plural(1, 'share'), plural(1000, 'share')]).toEqual(['1 share', '1,000 shares']);
});

test.each([
  [1_236_000_000, '$1.24B'],
  [-45_000_000, '−$45M'],
  [999_960_000, '$1B'],
  [12_500, '$12.5K'],
  [0, '$0'],
])('shortMoney(%s) is %s', (amount, text) => {
  expect(shortMoney(amount)).toBe(text);
});

test('other currencies are named', () => {
  expect(money('552.7', 'CAD')).toBe('CA$552.70');
  expect(gain('-3', 'EUR')).toBe('Down EUR 3.00');
});

test('what something is worth is shown to the cent', () => {
  expect(worth('145.3549')).toBe('US$145.35');
  expect(worth('x')).toBe('not available');
  expect(gain('-88.479')).toBe('Down US$88.48');
});

test('one share is not plural', () => {
  expect([shares('1'), shares('1.5')]).toEqual(['1 share', '1.5 shares']);
});
