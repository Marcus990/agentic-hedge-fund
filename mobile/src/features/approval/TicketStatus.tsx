import type { OrderProgressView, TicketView } from '@/api';
import { AppText, Notice } from '@/components';
import { dateTime, money, quantity } from '@/format';

/** Every state in words. A sent order is reported, not celebrated. */
export function TicketStatus({ ticket }: { ticket: TicketView }) {
  const { state, reasons, order, progress } = ticket;
  const isReal = order.mode === 'live';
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
          {isReal
            ? 'It is sent within 5 minutes or not at all. There is no need to approve it again.'
            : 'Your Mac keeps trying. There is no need to approve it again.'}
        </Notice>
      );
    case 'check_broker':
      return (
        <Notice tone="danger" title="Check this order in moomoo">
          {`It was sent, but moomoo did not confirm it. Look for it in the moomoo app before you trade ${order.symbol} again. This app never sends it twice.`}
        </Notice>
      );
    case 'submitted':
      return isReal ? (
        <RealOrder progress={progress} quantity={order.quantity} />
      ) : (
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

/** What moomoo did with the order, which can be nothing for a long time. */
function RealOrder({
  progress,
  quantity: wanted,
}: {
  progress: OrderProgressView | null;
  quantity: number;
}) {
  if (progress === null) {
    return (
      <Notice tone="info" title="Sent to moomoo">
        moomoo has the order. What came of it cannot be read right now.
      </Notice>
    );
  }
  const filled = `${quantity(progress.filled_quantity)} of ${wanted} shares`;
  const price = progress.average_price === null ? '' : ` at ${money(progress.average_price)} each`;
  const hasFills = progress.average_price !== null;
  switch (progress.state) {
    case 'working':
      return (
        <Notice tone="info" title="Waiting at moomoo">
          Nothing is filled yet. The order ends when the market closes. To cancel it, use the moomoo
          app.
        </Notice>
      );
    case 'partly_filled':
      return (
        <Notice tone="info" title="Partly filled">
          {`${filled}${price}. The rest is still waiting.`}
        </Notice>
      );
    case 'filled':
      return (
        <Notice tone="info" title="Filled">
          {`${filled}${price}.`}
        </Notice>
      );
    case 'cancelled':
    case 'failed':
      return (
        <Notice
          tone="caution"
          title={progress.state === 'failed' ? 'moomoo turned it down' : 'Ended at moomoo'}
        >
          <AppText>{hasFills ? `${filled}${price}.` : 'Nothing was bought or sold.'}</AppText>
          {progress.problem !== '' && <AppText>{progress.problem}</AppText>}
        </Notice>
      );
  }
}
