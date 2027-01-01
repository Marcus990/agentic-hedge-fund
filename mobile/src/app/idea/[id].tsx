import { router, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';

import { useAccount } from '@/accounts';
import type { PitchView, TicketView } from '@/api';
import { AppText, Button, ResourceView, Screen, SessionNotice } from '@/components';
import { SkipButton, TicketStatus } from '@/features/approval';
import { BlockedNotice } from '@/features/idea/BlockedNotice';
import { PitchDetails } from '@/features/idea/PitchDetails';
import { date, money, plural } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function IdeaScreen() {
  const { id, ticket: ticketId } = useLocalSearchParams<{ id: string; ticket?: string }>();
  const { client } = usePairedSession();
  const { account } = useAccount();
  const load = useCallback(async () => {
    const [research, ticket] = await Promise.all([
      client.pitch(account.id, id),
      ticketId === undefined ? null : client.ticket(ticketId),
    ]);
    return { research, ticket };
  }, [account.id, client, id, ticketId]);
  const resource = useResource(load);
  const pitch = resource.data?.research.pitch;

  return (
    <Screen
      title={pitch?.company_name ?? 'Idea'}
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ research, ticket }) => (
          <>
            <Status research={research} ticket={ticket} />
            <PitchDetails research={research} />
            {ticket?.state === 'awaiting_decision' && (
              <>
                <Button
                  label="Review the order"
                  hint="Shows the exact order. Nothing is approved yet."
                  onPress={() =>
                    router.push({ pathname: '/order/[id]', params: { id: ticket.order.id } })
                  }
                />
                <SkipButton ticketId={ticket.order.id} onDecided={resource.refresh} />
              </>
            )}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}

function Status({ research, ticket }: { research: PitchView; ticket: TicketView | null }) {
  if (ticket !== null) {
    const { side, quantity, symbol } = ticket.order;
    return (
      <>
        <AppText variant="strong">
          {side === 'buy' ? 'Buy' : 'Sell'} {plural(quantity, 'share')} of {symbol} ·{' '}
          {money(ticket.notional)}
        </AppText>
        <TicketStatus ticket={ticket} />
      </>
    );
  }
  if (research.blocked_because.length > 0) {
    return <BlockedNotice reasons={research.blocked_because} />;
  }
  return (
    <AppText variant="small" tone="muted">
      {research.pitch.symbol} · {date(research.pitch.created_at)}
    </AppText>
  );
}
