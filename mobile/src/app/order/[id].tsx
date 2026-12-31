import { router, useLocalSearchParams } from 'expo-router';
import { ActivityIndicator } from 'react-native';

import { AppText, Button, Notice, Screen, SessionNotice } from '@/components';
import { OrderDetails, SkipButton, TicketStatus, useApproval } from '@/features/approval';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';

/** Reviews one exact order. What it shows comes only from the challenge that gets signed. */
export default function OrderScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { approval, approve, reload, checkOutcome, showTicket } = useApproval(id);
  const faceIdIsAvailable = useFaceIdIsAvailable();

  return (
    <Screen title="Review the order">
      <SessionNotice />
      {body()}
    </Screen>
  );

  function body() {
    switch (approval.step) {
      case 'loading':
        return <ActivityIndicator accessibilityLabel="Loading the order" size="large" />;
      case 'review':
      case 'sending': {
        const isSending = approval.step === 'sending';
        return (
          <>
            {approval.note !== null && (
              <Notice tone="caution" title="Not approved yet">
                {approval.note}
              </Notice>
            )}
            <OrderDetails order={approval.challenge.order} notional={approval.challenge.notional} />
            {!faceIdIsAvailable && (
              <Notice tone="caution" title="Approvals are off">
                Face ID is not available. Set it up in the Settings app and allow it for this app.
              </Notice>
            )}
            <AppText tone="muted">
              Your Mac checks the safety rules again before it sends anything.
            </AppText>
            <Button
              label="Approve with Face ID"
              busy={isSending}
              disabled={!faceIdIsAvailable}
              onPress={() => void approve()}
            />
            <SkipButton ticketId={id} onDecided={showTicket} disabled={isSending} />
          </>
        );
      }
      case 'result': {
        const { ticket } = approval;
        const isOpen = ticket.state === 'awaiting_decision';
        return (
          <>
            {isOpen ? (
              <Notice tone="caution" title="Your approval did not arrive">
                Your Mac has no decision for this order. You can review it again.
              </Notice>
            ) : (
              <TicketStatus ticket={ticket} />
            )}
            <OrderDetails order={ticket.order} notional={ticket.notional} />
            {isOpen && <Button label="Review again" onPress={() => void reload()} />}
            {ticket.state === 'approved' && (
              <Button label="Check again" kind="secondary" onPress={() => void checkOutcome()} />
            )}
            <Button label="Done" kind="secondary" onPress={() => router.dismissTo('/')} />
          </>
        );
      }
      case 'unknown':
        return (
          <>
            <Notice tone="caution" title="Result not known">
              Your approval was sent, but your Mac did not answer. It may have been stored. Check
              before doing anything else.
            </Notice>
            <Button label="Check the order" onPress={() => void checkOutcome()} />
          </>
        );
      case 'failed':
        return (
          <>
            <Notice tone="caution" title="This cannot be approved now">
              {approval.message}
            </Notice>
            <Button label="Try again" kind="secondary" onPress={() => void reload()} />
          </>
        );
    }
  }
}
