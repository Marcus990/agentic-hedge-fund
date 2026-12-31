import { asApiError, type ApiClient, type ApiError, type TicketView } from '@/api';

/** What is known after a decision was sent. `null` means that the Mac could not be asked. */
export type Outcome = TicketView | null;

/**
 * Sends a decision once. When the answer leaves any doubt, it reads the order
 * instead of sending the decision again. Clear refusals are thrown.
 */
export async function decide(
  client: ApiClient,
  ticketId: string,
  send: () => Promise<TicketView>,
): Promise<Outcome> {
  try {
    return await send();
  } catch (reason) {
    const error = asApiError(reason);
    if (!needsReading(error)) throw error;
    return readOutcome(client, ticketId);
  }
}

export async function readOutcome(client: ApiClient, ticketId: string): Promise<Outcome> {
  return client.ticket(ticketId).catch(() => null);
}

/** True when the order may no longer be what the screen says. */
export function needsReading(error: ApiError): boolean {
  return (
    error.outcomeIsUnknown ||
    error.is('ticket_already_decided') ||
    error.is('ticket_expired') ||
    error.is('challenge_used')
  );
}
