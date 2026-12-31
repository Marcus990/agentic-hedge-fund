import { router } from 'expo-router';

import type { Idea } from '@/api';
import { AppText, Button, Card, Notice } from '@/components';
import { TicketStatus } from '@/features/approval';
import { money, plural } from '@/format';

export function IdeaCard({ idea: { pitch, ticket } }: { idea: Idea }) {
  const symbol = pitch?.symbol ?? ticket?.order.symbol ?? '';
  const order = ticket?.order;
  return (
    <Card>
      <AppText variant="heading">
        {pitch === null ? symbol : `${pitch.company_name} (${symbol})`}
      </AppText>
      {pitch !== null && <AppText>{pitch.variant_view}</AppText>}
      {ticket !== null && order !== undefined && (
        <AppText variant="strong">
          {order.side === 'buy' ? 'Buy' : 'Sell'} {plural(order.quantity, 'share')} for about{' '}
          {money(ticket.notional)}
        </AppText>
      )}
      {ticket === null ? (
        <Notice tone="info" title="Stopped by the safety rules">
          There is nothing to approve. You can still read the idea.
        </Notice>
      ) : (
        <TicketStatus ticket={ticket} />
      )}
      {pitch !== null ? (
        <Button
          label="Read the idea"
          kind="secondary"
          hint={`Opens the idea about ${pitch.company_name}`}
          onPress={() =>
            router.push({
              pathname: '/idea/[id]',
              params: { id: pitch.id, ...(order && { ticket: order.id }) },
            })
          }
        />
      ) : (
        order !== undefined && (
          <Button
            label="Review the order"
            kind="secondary"
            onPress={() => router.push({ pathname: '/order/[id]', params: { id: order.id } })}
          />
        )
      )}
    </Card>
  );
}
