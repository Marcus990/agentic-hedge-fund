import { StyleSheet, View } from 'react-native';

import type { OrderView } from '@/api';
import { AppText, Card, DetailRow } from '@/components';
import { dateTime, money, plural } from '@/format';
import { space } from '@/theme';

/** One exact order, using only the values that are passed in. */
export function OrderDetails({ order, notional }: { order: OrderView; notional: string }) {
  const isBuy = order.side === 'buy';
  const limit = isBuy ? 'at most' : 'at least';
  return (
    <>
      <View style={styles.summary}>
        <AppText variant="heading">
          {isBuy ? 'Buy' : 'Sell'} {plural(order.quantity, 'share')} of {order.symbol}
        </AppText>
        <View accessible accessibilityLabel={`Total, ${limit}: ${money(notional)}`}>
          <AppText variant="display" numberOfLines={1} adjustsFontSizeToFit>
            {money(notional)}
          </AppText>
          <AppText variant="small" tone="muted">
            {isBuy ? 'At most' : 'At least'}, before trading fees
          </AppText>
        </View>
      </View>
      <Card>
        <DetailRow
          label="Limit price"
          value={`${money(order.limit_price)} a share`}
          explanation={
            isBuy ? 'At a higher price, nothing is bought.' : 'At a lower price, nothing is sold.'
          }
        />
        <DetailRow label="Open until" value={dateTime(order.expires_at)} />
        <DetailRow
          label={isBuy ? 'Paid with' : 'Paid in'}
          value={order.mode === 'live' ? 'Your real money at moomoo' : 'Practice money'}
        />
      </Card>
    </>
  );
}

const styles = StyleSheet.create({ summary: { gap: space.sm } });
