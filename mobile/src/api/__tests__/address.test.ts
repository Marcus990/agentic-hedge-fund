import { parseAddress } from '../address';

test.each([
  ['https://mac.example.ts.net', 'https://mac.example.ts.net'],
  ['  mac.example.ts.net/ ', 'https://mac.example.ts.net'],
  ['https://mac.example.ts.net:8443', 'https://mac.example.ts.net:8443'],
  ['http://localhost:8000', 'http://localhost:8000'],
  ['http://127.0.0.1:8000', 'http://127.0.0.1:8000'],
])('accepts %s', (typed, url) => {
  expect(parseAddress(typed)).toEqual({ ok: true, url });
});

test.each([
  '',
  '   ',
  'https://',
  'http://mac.example.ts.net',
  'http://192.168.1.4:8000',
  'http://localhost.example.com',
  'ftp://mac.example.ts.net',
  'https://user:pass@mac.example.ts.net',
  'https://mac.example.ts.net/v1',
  'https://mac.example.ts.net/?a=1',
  'https://mac.example.ts.net/#a',
])('refuses "%s" with a reason', (typed) => {
  const result = parseAddress(typed);
  expect(result.ok).toBe(false);
  expect(!result.ok && result.reason).toMatch(/\.$/);
});
