import { router } from 'expo-router';

import type { Idea } from '@/api';
import { AppText, Button, Card } from '@/components';
import { TicketStatus } from '@/features/approval';
import { money, plural } from '@/format';

import { BlockedNotice } from '@/features/idea/BlockedNotice';

/** Short on purpose. The whole case is on the next page. */
export function IdeaCard({ idea }: { idea: Idea }) {
  const { pitch, ticket, blocked_because: blockedBecause } = idea;
  const order = ticket?.order;
  const name = pitch?.company_name ?? order?.symbol ?? '';
  const open = () => {
    if (pitch !== null) {
      const params = { id: pitch.id, ...(order && { ticket: order.id }) };
      router.push({ pathname: '/idea/[id]', params });
    } else if (order !== undefined) {
      router.push({ pathname: '/order/[id]', params: { id: order.id } });
    }
  };
  return (
    <Card>
      <AppText variant="small" tone="accent">
        {pitch === null ? 'Order' : 'New idea'}
      </AppText>
      <AppText variant="heading">{name}</AppText>
      {ticket !== null && order !== undefined && (
        <AppText variant="strong">
          {order.side === 'buy' ? 'Buy' : 'Sell'} {plural(order.quantity, 'share')} ·{' '}
          {money(ticket.notional)}
        </AppText>
      )}
      {pitch !== null && (
        <AppText tone="muted" numberOfLines={3}>
          {pitch.variant_view}
        </AppText>
      )}
      {ticket === null ? (
        <BlockedNotice reasons={blockedBecause} />
      ) : (
        <TicketStatus ticket={ticket} />
      )}
      <Button label={`Review ${name}`} hint="Nothing is approved yet" onPress={open} />
    </Card>
  );
}
