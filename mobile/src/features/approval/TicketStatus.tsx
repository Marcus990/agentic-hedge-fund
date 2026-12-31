import type { TicketView } from '@/api';
import { AppText, Notice } from '@/components';
import { dateTime } from '@/format';

/** Every state in words. A sent order is reported, not celebrated. */
export function TicketStatus({ ticket: { state, reasons, order } }: { ticket: TicketView }) {
  switch (state) {
    case 'awaiting_decision':
      return (
        <Notice tone="info" title="Waiting for your decision">
          {`Open until ${dateTime(order.expires_at)}. If you do nothing, no order is placed.`}
        </Notice>
      );
    case 'expired':
      return (
        <Notice tone="info" title="Expired">
          The time to decide has passed. No order was placed.
        </Notice>
      );
    case 'skipped':
      return (
        <Notice tone="info" title="Skipped">
          You decided against this. No order was placed.
        </Notice>
      );
    case 'approved':
      return (
        <Notice tone="caution" title="Approved, result not known yet">
          Your Mac keeps trying to send the order. There is no need to approve it again.
        </Notice>
      );
    case 'submitted':
      return (
        <Notice tone="info" title="Sent">
          The paper account has the order. It is only filled if the price reaches your limit.
        </Notice>
      );
    case 'rejected':
      return (
        <Notice tone="caution" title="Stopped after your approval">
          <AppText>No order was placed.</AppText>
          {reasons.map((reason) => (
            <AppText key={reason}>• {reason}</AppText>
          ))}
        </Notice>
      );
  }
}
