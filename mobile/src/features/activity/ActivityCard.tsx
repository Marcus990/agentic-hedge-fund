import type { ActivityItem, ActivityKind } from '@/api';
import { AppText, Card } from '@/components';
import { settingLabel } from '@/features/labels';
import { dateTime, money, plural } from '@/format';

const TITLES: Record<ActivityKind, string> = {
  order_approved: 'You approved an order',
  order_skipped: 'You skipped an order',
  order_submitted: 'The paper account got an order',
  order_rejected: 'An order was stopped',
  kill_switch_on: 'Kill switch turned on',
  kill_switch_off: 'Kill switch turned off',
  preferences_changed: 'Settings changed',
  dividend_paid: 'A dividend was paid',
  position_closed: 'You closed a position that stopped trading',
};

export function ActivityCard({ item }: { item: ActivityItem }) {
  const { kind, order, details } = item;
  const lines = kind === 'preferences_changed' ? details.map(settingLabel) : details;
  return (
    <Card>
      <AppText variant="strong">{TITLES[kind]}</AppText>
      {order !== null && (
        <AppText>
          {order.side === 'buy' ? 'Buy' : 'Sell'} {plural(order.quantity, 'share')} of{' '}
          {order.symbol} at {money(order.limit_price)}{' '}
          {order.side === 'buy' ? 'or less' : 'or more'}
        </AppText>
      )}
      {lines.map((line, index) => (
        <AppText key={index}>• {line}</AppText>
      ))}
      <AppText variant="small" tone="muted">
        {dateTime(item.occurred_at)}
      </AppText>
    </Card>
  );
}
