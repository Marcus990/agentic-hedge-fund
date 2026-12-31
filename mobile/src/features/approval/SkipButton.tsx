import { useCallback } from 'react';
import { Alert } from 'react-native';

import type { TicketView } from '@/api';
import { Button, Notice } from '@/components';
import { useAction } from '@/hooks/use-action';
import { usePairedSession } from '@/session';

import { decide } from './decisions';

interface SkipButtonProps {
  ticketId: string;
  onDecided: (ticket: TicketView) => void;
  disabled?: boolean;
}

export function SkipButton({ ticketId, onDecided, disabled }: SkipButtonProps) {
  const { client } = usePairedSession();
  const skip = useCallback(async () => {
    const ticket = await decide(client, ticketId, () => client.skipTicket(ticketId));
    if (ticket === null || ticket.state === 'awaiting_decision') {
      throw new Error('Your Mac did not confirm this. The order stays open until it expires.');
    }
    onDecided(ticket);
  }, [client, ticketId, onDecided]);
  const { run, isBusy, error } = useAction(skip);

  const confirm = () =>
    Alert.alert('Skip this order?', 'It is closed for good, and nothing is bought or sold.', [
      { text: 'Keep it', style: 'cancel' },
      { text: 'Skip', onPress: () => run() },
    ]);

  return (
    <>
      {error !== null && (
        <Notice tone="caution" title="Not skipped">
          {error}
        </Notice>
      )}
      <Button label="Skip" kind="secondary" busy={isBusy} disabled={disabled} onPress={confirm} />
    </>
  );
}
