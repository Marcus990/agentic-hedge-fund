import type { ActivityItem, ActivityKind } from '@/api';
import { ListRow } from '@/components';
import { settingLabel } from '@/features/labels';
import { dateTime, money, plural } from '@/format';

const TITLES: Record<ActivityKind, string> = {
  order_approved: 'You approved an order',
  order_skipped: 'You skipped an order',
  order_submitted: 'Order sent',
  order_rejected: 'Order stopped',
  kill_switch_on: 'Kill switch turned on',
  kill_switch_off: 'Kill switch turned off',
  live_trading_on: 'Real orders turned on',
  live_trading_off: 'Real orders turned off',
  preferences_changed: 'Settings changed',
  dividend_paid: 'Dividend paid',
  position_closed: 'Position closed',
};

export function ActivityRow({ item }: { item: ActivityItem }) {
  const { kind, order, details } = item;
  return (
    <ListRow
      title={order?.mode === 'live' ? `${TITLES[kind]} (real money)` : TITLES[kind]}
      detail={dateTime(item.occurred_at)}
      notes={kind === 'preferences_changed' ? details.map(settingLabel) : details}
      {...(order !== null && {
        badge: order.symbol,
        value: `${order.side === 'buy' ? 'Buy' : 'Sell'} ${plural(order.quantity, 'share')}`,
        valueDetail: `${money(order.limit_price)} or ${order.side === 'buy' ? 'less' : 'more'}`,
      })}
    />
  );
}
