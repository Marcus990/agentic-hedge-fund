import { router, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';

import type { PitchView, TicketView } from '@/api';
import { Button, Notice, ResourceView, Screen, SessionNotice } from '@/components';
import { SkipButton, TicketStatus } from '@/features/approval';
import { BlockedNotice } from '@/features/today/BlockedNotice';
import { PitchDetails } from '@/features/today/PitchDetails';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function IdeaScreen() {
  const { id, ticket: ticketId } = useLocalSearchParams<{ id: string; ticket?: string }>();
  const { client } = usePairedSession();
  const load = useCallback(async () => {
    const [research, ticket] = await Promise.all([
      client.pitch(id),
      ticketId === undefined ? null : client.ticket(ticketId),
    ]);
    return { research, ticket };
  }, [client, id, ticketId]);
  const resource = useResource(load);
  const pitch = resource.data?.research.pitch;

  return (
    <Screen
      title={pitch === undefined ? 'Idea' : `${pitch.company_name} (${pitch.symbol})`}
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
  if (ticket !== null) return <TicketStatus ticket={ticket} />;
  if (research.blocked_because.length > 0) {
    return <BlockedNotice reasons={research.blocked_because} />;
  }
  return (
    <Notice tone="info" title="Only the research is shown here">
      If this idea has an order that is still open, it is on the Today screen.
    </Notice>
  );
}
