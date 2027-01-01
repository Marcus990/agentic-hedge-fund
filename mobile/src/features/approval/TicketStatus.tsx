import type { TicketView } from '@/api';
import { AppText, Notice } from '@/components';
import { dateTime } from '@/format';

/** Every state in words. A sent order is reported, not celebrated. */
export function TicketStatus({ ticket: { state, reasons, order } }: { ticket: TicketView }) {
  switch (state) {
    case 'awaiting_decision':
      return (
        <AppText variant="small" tone="muted">
          Open until {dateTime(order.expires_at)}
        </AppText>
      );
    case 'expired':
      return (
        <Notice tone="info" title="Expired">
          No order was placed.
        </Notice>
      );
    case 'skipped':
      return (
        <Notice tone="info" title="Skipped">
          No order was placed.
        </Notice>
      );
    case 'approved':
      return (
        <Notice tone="caution" title="Approved, result not known yet">
          Your Mac keeps trying. There is no need to approve it again.
        </Notice>
      );
    case 'submitted':
      return (
        <Notice tone="info" title="Sent">
          Your practice account has the order.
        </Notice>
      );
    case 'rejected':
      return (
        <Notice tone="caution" title="Stopped after your approval">
          <AppText>No order was placed.</AppText>
          {reasons.map((reason) => (
            <AppText key={reason}>{reason}</AppText>
          ))}
        </Notice>
      );
  }
}
