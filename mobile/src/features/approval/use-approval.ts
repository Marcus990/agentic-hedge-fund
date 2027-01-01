import { useCallback, useEffect, useRef, useState } from 'react';

import {
  ApiError,
  asApiError,
  type OrderChallengeView,
  type OrderView,
  type TicketView,
} from '@/api';
import { plural } from '@/format';
import { messageOf } from '@/hooks/use-action';
import { usePairedSession, useSession } from '@/session';
import { orderApprovalMessage } from '@/signing';

import { decide, needsReading, readOutcome, type Outcome } from './decisions';

/** The Mac forgets a challenge after two minutes. Asking Face ID later would be pointless. */
const CHALLENGE_LIFETIME_MS = 120_000;

interface Review {
  step: 'review' | 'sending';
  /** The only source of what the screen shows, and already checked against its digest. */
  challenge: OrderChallengeView;
  message: Uint8Array;
  receivedAt: number;
  note: string | null;
}

export type Approval =
  | { step: 'loading' }
  | Review
  | { step: 'result'; ticket: TicketView }
  /** The decision was sent, but nobody can say yet what came of it. */
  | { step: 'unknown' }
  | { step: 'failed'; message: string };

export function useApproval(ticketId: string) {
  const { client } = usePairedSession();
  const { sign } = useSession();
  const [approval, setApproval] = useState<Approval>({ step: 'loading' });

  const checkOutcome = async () => setApproval(resultOf(await readOutcome(client, ticketId)));

  /** Asks for a new challenge, which also makes any earlier one useless. */
  const startReview = useCallback(
    async (note: string | null): Promise<Approval> => {
      try {
        const challenge = await client.challengeTicket(ticketId);
        const message = orderApprovalMessage(challenge, ticketId);
        return { step: 'review', challenge, message, receivedAt: Date.now(), note };
      } catch (reason) {
        if (reason instanceof ApiError && needsReading(reason)) {
          const ticket = await readOutcome(client, ticketId);
          if (ticket !== null && ticket.state !== 'awaiting_decision') return resultOf(ticket);
        }
        return { step: 'failed', message: messageOf(reason) };
      }
    },
    [client, ticketId],
  );

  useEffect(() => {
    let isCurrent = true;
    void startReview(null).then((next) => isCurrent && setApproval(next));
    return () => {
      isCurrent = false;
    };
  }, [startReview]);

  const reload = async (note: string | null = null) => {
    setApproval({ step: 'loading' });
    setApproval(await startReview(note));
  };

  const approveOnce = async () => {
    if (approval.step !== 'review') return;
    const { challenge, message, receivedAt } = approval;
    if (Date.now() - receivedAt >= CHALLENGE_LIFETIME_MS) {
      return reload('Some time passed, so the details were loaded again. Check them once more.');
    }
    setApproval({ ...approval, step: 'sending', note: null });
    let signature: string;
    try {
      signature = await sign(message, promptFor(challenge));
    } catch (reason) {
      return setApproval({ ...approval, note: messageOf(reason) });
    }
    try {
      const ticket = await decide(client, ticketId, () =>
        client.approveTicket(ticketId, { nonce: challenge.nonce, signature }),
      );
      setApproval(resultOf(ticket));
    } catch (reason) {
      const error = asApiError(reason);
      const isOutdated =
        error.is('challenge_expired') ||
        error.is('challenge_mismatch') ||
        error.is('challenge_not_found');
      if (isOutdated) return reload(error.message);
      setApproval({ step: 'failed', message: error.message });
    }
  };

  // A second tap can arrive before the button is drawn as busy.
  const isApproving = useRef(false);
  const approve = async () => {
    if (isApproving.current) return;
    isApproving.current = true;
    await approveOnce().finally(() => {
      isApproving.current = false;
    });
  };

  const showTicket = (ticket: TicketView) => setApproval(resultOf(ticket));

  return { approval, approve, reload, checkOutcome, showTicket };
}

/** The order on the screen, if there is one. */
export function orderOf(approval: Approval): OrderView | undefined {
  if (approval.step === 'result') return approval.ticket.order;
  return 'challenge' in approval ? approval.challenge.order : undefined;
}

function resultOf(ticket: Outcome): Approval {
  return ticket === null ? { step: 'unknown' } : { step: 'result', ticket };
}

function promptFor({ order }: OrderChallengeView): string {
  const verb = order.side === 'buy' ? 'buying' : 'selling';
  const kind = order.mode === 'live' ? 'REAL' : 'practice';
  return `Approve ${verb} ${plural(order.quantity, 'share')} of ${order.symbol} with ${kind} money`;
}
