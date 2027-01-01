import { Decimal } from 'decimal.js';
import { useCallback, useState } from 'react';

import {
  asApiError,
  type Account,
  type ApiClient,
  type LiveLimitsOutput,
  type LiveTradingChallengeView,
  type LiveTradingView,
} from '@/api';
import { AppText, Button, Card, DetailRow, Notice, ResourceView, TextField } from '@/components';
import { dateTime, money } from '@/format';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession, useSession } from '@/session';
import { liveTradingOnMessage } from '@/signing';

const AMOUNT = /^\d{1,7}(\.\d{1,2})?$/;

interface Review {
  challenge: LiveTradingChallengeView;
  message: Uint8Array;
}

/** Turning real orders off takes one tap. Turning them on needs limits and Face ID. */
export function RealOrdersCard({ account }: { account: Account }) {
  const { client } = usePairedSession();
  const resource = useResource(
    useCallback(() => client.liveTrading(account.id), [client, account.id]),
  );
  const { refresh } = resource;
  const [isChanging, setIsChanging] = useState(false);
  const close = useCallback(() => setIsChanging(false), []);

  const turnOff = useAction(
    useCallback(
      () =>
        sendAndRead(
          client,
          account.id,
          () => client.turnLiveTradingOff(account.id),
          (limits) => limits === null,
        ).finally(refresh),
      [account.id, client, refresh],
    ),
  );

  return (
    <Card>
      <AppText variant="heading">Real orders in {account.name}</AppText>
      <AppText tone="muted">
        Lets you approve orders that use real money. Each one still needs your Face ID.
      </AppText>
      <ResourceView resource={resource}>
        {(view) => (
          <>
            <State view={view} />
            {view.limits !== null && (
              <Button
                label="Turn off real orders"
                kind="danger"
                busy={turnOff.isBusy}
                onPress={() => turnOff.run()}
              />
            )}
            {isChanging ? (
              <LimitsForm account={account} onDone={close} onChanged={refresh} />
            ) : (
              <Button
                label={view.limits === null ? 'Turn on real orders…' : 'Change the limits…'}
                kind="secondary"
                hint="Asks for your limits, and then for Face ID"
                onPress={() => setIsChanging(true)}
              />
            )}
          </>
        )}
      </ResourceView>
      {turnOff.error !== null && (
        <Notice tone="danger" title="Real orders may still be on">
          {turnOff.error}
        </Notice>
      )}
    </Card>
  );
}

function State({ view }: { view: LiveTradingView }) {
  const { limits, changed_at: changedAt, allowed_by_broker: isAllowed } = view;
  return (
    <>
      <AppText variant="strong" tone={limits === null ? 'text' : 'caution'}>
        {limits === null ? 'They are off' : 'They are on'}
      </AppText>
      {changedAt !== null && (
        <AppText variant="small" tone="muted">
          Since {dateTime(changedAt)}
        </AppText>
      )}
      {limits !== null && <Limits limits={limits} />}
      {!isAllowed && (
        <Notice tone="caution" title="moomoo does not allow orders yet">
          On your Mac, run connect-moomoo with --allow-orders and tick Trade Execution.
        </Notice>
      )}
    </>
  );
}

function Limits({ limits }: { limits: LiveLimitsOutput }) {
  return (
    <>
      <DetailRow label="Most in one order" value={money(limits.largest_order)} />
      <DetailRow label="Most in one day" value={money(limits.largest_day)} />
    </>
  );
}

interface LimitsFormProps {
  account: Account;
  onDone: () => void;
  onChanged: () => void;
}

function LimitsForm({ account, onDone, onChanged }: LimitsFormProps) {
  const { client } = usePairedSession();
  const { sign } = useSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const [order, setOrder] = useState('');
  const [day, setDay] = useState('');
  const [review, setReview] = useState<Review | null>(null);

  const start = useAction(
    useCallback(async () => {
      const limits = readLimits(order.trim(), day.trim());
      const challenge = await client.challengeLiveTradingOn(account.id, limits);
      setReview({ challenge, message: liveTradingOnMessage(challenge, account.id, limits) });
    }, [account.id, client, day, order]),
  );
  const confirm = useAction(
    useCallback(
      async ({ challenge, message }: Review) => {
        const { limits } = challenge.change;
        const signature = await sign(message, `Turn on real orders in ${account.name}`);
        // Used up by now, whatever the answer is. Another attempt needs a new one.
        setReview(null);
        const answer = { nonce: challenge.nonce, signature };
        await sendAndRead(
          client,
          account.id,
          () => client.turnLiveTradingOn(account.id, limits, answer),
          (now) => now !== null && isSame(now, limits),
        ).finally(onChanged);
        onDone();
      },
      [account, client, onChanged, onDone, sign],
    ),
  );
  const error = confirm.error ?? start.error;

  return (
    <>
      {error !== null && (
        <Notice tone="danger" title="Not confirmed">
          {error}
        </Notice>
      )}
      {review === null ? (
        <>
          <TextField
            label="Most in one order, in US dollars"
            value={order}
            onChangeText={setOrder}
            keyboardType="decimal-pad"
          />
          <TextField
            label="Most in one day, in US dollars"
            help="An order above a limit is stopped. Your preferences also set a smallest order for purchases."
            value={day}
            onChangeText={setDay}
            keyboardType="decimal-pad"
          />
          <Button label="Continue" busy={start.isBusy || confirm.isBusy} onPress={start.run} />
          <Button label="Cancel" kind="secondary" onPress={onDone} />
        </>
      ) : (
        <>
          <Notice tone="caution" title="Allow orders with real money?">
            {`Orders that you approve in ${account.name} will then go to moomoo.`}
          </Notice>
          <Limits limits={review.challenge.change.limits} />
          {!faceIdIsAvailable && (
            <Notice tone="caution" title="This cannot be confirmed">
              Face ID is not available. Set it up in the Settings app and allow it for this app.
            </Notice>
          )}
          <Button
            label="Turn on with Face ID"
            busy={confirm.isBusy}
            disabled={!faceIdIsAvailable}
            onPress={() => confirm.run(review)}
          />
          <Button
            label="Go back"
            kind="secondary"
            disabled={confirm.isBusy}
            onPress={() => setReview(null)}
          />
        </>
      )}
    </>
  );
}

function readLimits(order: string, day: string): LiveLimitsOutput {
  const areAmounts = [order, day].every((text) => AMOUNT.test(text) && Number(text) > 0);
  if (!areAmounts) throw new Error('Enter two amounts, such as 500 and 1000.');
  if (new Decimal(day).lessThan(order)) {
    throw new Error('The limit for a day cannot be below the one for an order.');
  }
  return { largest_order: order, largest_day: day };
}

function isSame(first: LiveLimitsOutput, second: LiveLimitsOutput): boolean {
  return (
    new Decimal(first.largest_order).equals(second.largest_order) &&
    new Decimal(first.largest_day).equals(second.largest_day)
  );
}

/** Reports a failure only if the account is not in the wanted state afterwards. */
async function sendAndRead(
  client: ApiClient,
  accountId: string,
  send: () => Promise<unknown>,
  isWanted: (limits: LiveLimitsOutput | null) => boolean,
) {
  try {
    await send();
  } catch (reason) {
    const error = asApiError(reason);
    if (!error.outcomeIsUnknown) throw error;
    const isDone = await client.liveTrading(accountId).then(
      ({ limits }) => isWanted(limits),
      () => false,
    );
    if (!isDone) throw error;
  }
}
