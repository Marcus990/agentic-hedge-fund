import type { OrderView, PreferencesContentOutput } from '@/api';

import { killSwitchOffMessage, orderApprovalMessage, preferencesMessage } from '../actions';
import { UnsafeChallengeError } from '../challenge';
import { contentDigest } from '../digest';
import { vectors } from './vectors';

const NONCE = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8';
const EXPIRES = '2026-01-05T14:02:00Z';
const text = (message: Uint8Array) => new TextDecoder().decode(message);

describe('approving an order', () => {
  const order = JSON.parse(vectors.canonical_order) as OrderView;
  const challenge = {
    purpose: 'order-approval',
    nonce: NONCE,
    subject: order.id,
    digest: contentDigest(order),
    decision: 'approve',
    expires_at: EXPIRES,
    order,
    notional: '425',
  };

  test('gives the documented message', () => {
    expect(text(orderApprovalMessage(challenge, order.id))).toBe(vectors.message);
  });

  test('refuses an order other than the one that was opened', () => {
    expect(() => orderApprovalMessage(challenge, NONCE)).toThrow(UnsafeChallengeError);
  });

  test.each(['4.25', '425.01', '', 'NaN'])('refuses a total of "%s"', (notional) => {
    expect(() => orderApprovalMessage({ ...challenge, notional }, order.id)).toThrow(
      UnsafeChallengeError,
    );
  });
});

describe('turning off the kill switch', () => {
  const change = { change_id: 12, is_on: false as const };
  const challenge = {
    purpose: 'kill-switch-off',
    nonce: NONCE,
    subject: '12',
    digest: contentDigest(change),
    decision: 'turn-off',
    expires_at: EXPIRES,
    change,
  };

  test('signs one use of the switch', () => {
    expect(text(killSwitchOffMessage(challenge)).split('\n').slice(1, 4)).toEqual([
      'kill-switch-off',
      NONCE,
      '12',
    ]);
  });

  test('refuses a subject for another use', () => {
    expect(() => killSwitchOffMessage({ ...challenge, subject: '13' })).toThrow(
      UnsafeChallengeError,
    );
  });
});

describe('changing preferences', () => {
  const preferences: PreferencesContentOutput = {
    horizon_years: 10,
    excluded_symbols: ['ACME', 'BETA'],
    excluded_sectors: [],
    limits: {
      max_pick_sleeve: '0.2',
      max_position: '0.05',
      max_sector: '0.1',
      min_order_value: '400',
      warn_trades_per_week: 3,
      max_trades_per_week: 5,
      max_trades_per_year: 24,
      warn_sell_within_days: 90,
    },
  };
  const challenge = {
    purpose: 'preferences-change',
    nonce: NONCE,
    subject: 'preferences',
    digest: contentDigest(preferences),
    decision: 'apply',
    expires_at: EXPIRES,
    preferences,
    loosens: ['limits.max_pick_sleeve'],
  };

  test('accepts the same change written differently', () => {
    const typed = {
      ...preferences,
      excluded_symbols: ['BETA', 'ACME'],
      limits: { ...preferences.limits, max_pick_sleeve: '0.20' },
    };
    expect(text(preferencesMessage(challenge, typed))).toContain('\npreferences\n');
  });

  test.each<[string, PreferencesContentOutput]>([
    ['a limit', { ...preferences, limits: { ...preferences.limits, max_position: '0.5' } }],
    ['the horizon', { ...preferences, horizon_years: 11 }],
    ['an exclusion', { ...preferences, excluded_symbols: ['ACME'] }],
  ])('refuses when the Mac changed %s', (_, proposed) => {
    expect(() => preferencesMessage(challenge, proposed)).toThrow(UnsafeChallengeError);
  });
});
