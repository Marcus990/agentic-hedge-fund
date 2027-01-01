import { Decimal } from 'decimal.js';

import type {
  KillSwitchChallengeView,
  LiveLimitsOutput,
  LiveTradingChallengeView,
  OrderChallengeView,
  PositionChallengeView,
  PreferencesChallengeView,
  PreferencesContentOutput,
} from '@/api';

import { messageToSign, UnsafeChallengeError } from './challenge';

/** `notional` is outside the digest, so it is recalculated from the values that are inside. */
export function orderApprovalMessage(challenge: OrderChallengeView, ticketId: string): Uint8Array {
  const { order, notional } = challenge;
  const total = valueOf(order.quantity, order.limit_price);
  if (order.id !== ticketId || !isSameNumber(notional, total)) {
    throw new UnsafeChallengeError();
  }
  return messageToSign(
    challenge,
    { purpose: 'order-approval', subject: ticketId, decision: 'approve' },
    order,
  );
}

export function killSwitchOffMessage(challenge: KillSwitchChallengeView): Uint8Array {
  return messageToSign(
    challenge,
    {
      purpose: 'kill-switch-off',
      subject: String(challenge.change.change_id),
      decision: 'turn-off',
    },
    challenge.change,
  );
}

/** The account must be the one on the screen, and the limits the ones the owner typed. */
export function liveTradingOnMessage(
  challenge: LiveTradingChallengeView,
  accountId: string,
  limits: LiveLimitsOutput,
): Uint8Array {
  const { change } = challenge;
  if (change.account_id !== accountId || !isSameValue(change.limits, limits)) {
    throw new UnsafeChallengeError();
  }
  return messageToSign(
    challenge,
    { purpose: 'live-trading-on', subject: accountId, decision: 'turn-on' },
    change,
  );
}

/** Also checks that the Mac is asking about the change the owner made, and not another one. */
export function preferencesMessage(
  challenge: PreferencesChallengeView,
  proposed: PreferencesContentOutput,
): Uint8Array {
  if (!isSameValue(challenge.preferences, proposed)) throw new UnsafeChallengeError();
  return messageToSign(
    challenge,
    { purpose: 'preferences-change', subject: 'preferences', decision: 'apply' },
    challenge.preferences,
  );
}

/** `proceeds` is outside the digest. The account must be the one on the screen, and the price must be the one that the owner typed. */
export function positionCloseMessage(
  challenge: PositionChallengeView,
  accountId: string,
  symbol: string,
  price: string,
): Uint8Array {
  const { change, proceeds } = challenge;
  const isAsked =
    change.account_id === accountId &&
    change.symbol === symbol &&
    isSameNumber(change.price_per_share, price);
  if (!isAsked || !isSameNumber(proceeds, valueOf(change.quantity, change.price_per_share))) {
    throw new UnsafeChallengeError();
  }
  return messageToSign(
    challenge,
    { purpose: 'position-close', subject: symbol, decision: 'close' },
    change,
  );
}

function valueOf(quantity: number, price: string): string {
  if (!isDecimal(price)) throw new UnsafeChallengeError();
  return new Decimal(price).times(quantity).toFixed();
}

/** Equal apart from how decimals are written and how lists are ordered. */
function isSameValue(first: unknown, second: unknown): boolean {
  if (Array.isArray(first) && Array.isArray(second)) {
    const [a, b] = [[...first].sort(), [...second].sort()];
    return a.length === b.length && a.every((item, index) => item === b[index]);
  }
  if (isRecord(first) && isRecord(second)) {
    const keys = new Set([...Object.keys(first), ...Object.keys(second)]);
    return [...keys].every((key) => isSameValue(first[key], second[key]));
  }
  if (typeof first === 'string' && typeof second === 'string') return isSameNumber(first, second);
  return first === second;
}

function isSameNumber(first: string, second: string): boolean {
  if (!isDecimal(first) || !isDecimal(second)) return first === second;
  return new Decimal(first).equals(second);
}

function isDecimal(text: string): boolean {
  return /^-?\d+(\.\d+)?$/.test(text);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
