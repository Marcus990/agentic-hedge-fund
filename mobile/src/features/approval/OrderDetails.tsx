import type { OrderView } from '@/api';
import { AppText, Card, DetailRow } from '@/components';
import { dateTime, money, plural } from '@/format';

/** One exact order, using only the values that are passed in. */
export function OrderDetails({ order, notional }: { order: OrderView; notional: string }) {
  const isBuy = order.side === 'buy';
  return (
    <Card>
      <AppText variant="heading">
        {isBuy ? 'Buy' : 'Sell'} {plural(order.quantity, 'share')} of {order.symbol}
      </AppText>
      <DetailRow
        label="Limit price"
        value={`${money(order.limit_price)} a share`}
        explanation={
          isBuy
            ? 'The most that will be paid for each share. At a higher price, nothing is bought.'
            : 'The least that will be accepted for each share. At a lower price, nothing is sold.'
        }
      />
      <DetailRow
        label={isBuy ? 'Total, at most' : 'Total, at least'}
        value={money(notional)}
        explanation="Before trading fees."
      />
      <DetailRow label="Open until" value={dateTime(order.expires_at)} />
      <DetailRow label="Money used" value="Practice money (paper trading)" />
    </Card>
  );
}
