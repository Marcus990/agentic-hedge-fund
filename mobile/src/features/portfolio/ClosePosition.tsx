import { router } from 'expo-router';
import { useCallback, useState } from 'react';

import { useAccount } from '@/accounts';
import { asApiError, type PositionChallengeView, type PositionChange } from '@/api';
import { AppText, Button, Card, DetailRow, Notice, TextField } from '@/components';
import { date, money, plural } from '@/format';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { usePairedSession, useSession } from '@/session';
import { positionCloseMessage } from '@/signing';

/** US dollars, with the four decimals that the Mac accepts. */
const PRICE = /^\d{1,6}(\.\d{1,4})?$/;

interface Review {
  challenge: PositionChallengeView;
  message: Uint8Array;
}

/** Ends a holding that no order can sell. What gets signed comes only from the challenge. */
export function ClosePosition({ symbol }: { symbol: string }) {
  const { client } = usePairedSession();
  const { account } = useAccount();
  const { sign } = useSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const [price, setPrice] = useState('');
  const [review, setReview] = useState<Review | null>(null);
  const [closed, setClosed] = useState<PositionChange | null>(null);

  const start = useAction(
    useCallback(async () => {
      const amount = price.trim();
      if (!PRICE.test(amount)) {
        throw new Error('Enter an amount such as 42.50, or 0 if you got nothing.');
      }
      const challenge = await client.challengePositionClose(account.id, symbol, amount);
      setReview({
        challenge,
        message: positionCloseMessage(challenge, account.id, symbol, amount),
      });
    }, [account.id, client, price, symbol]),
  );
  const confirm = useAction(
    useCallback(
      async ({ challenge, message }: Review) => {
        const { change, nonce } = challenge;
        const signature = await sign(message, `Close ${symbol} in ${account.name}`);
        // Used up by now, whatever the answer is. Another attempt needs a new one.
        setReview(null);
        try {
          const answer = { nonce, signature };
          setClosed(await client.closePosition(account.id, symbol, change.price_per_share, answer));
        } catch (reason) {
          const error = asApiError(reason);
          if (!error.outcomeIsUnknown) throw error;
          throw new Error('Your Mac did not confirm this. Check your portfolio first.');
        }
      },
      [account, client, sign, symbol],
    ),
  );
  const error = confirm.error ?? start.error;

  if (closed !== null) {
    return (
      <>
        <Notice tone="info" title="Position closed">
          {`${plural(closed.quantity, 'share')} of ${symbol} left ${account.name}.`}
        </Notice>
        <Button label="Done" onPress={() => router.dismissTo('/')} />
      </>
    );
  }
  return (
    <>
      {error !== null && (
        <Notice tone="danger" title="Not closed">
          {error}
        </Notice>
      )}
      {review === null ? (
        <>
          <AppText>
            {symbol} has had no price for several days, so it cannot be sold. If the company was
            bought or went bankrupt, enter what each share paid. If trading is only paused, or the
            stock has a new symbol, leave it open.
          </AppText>
          <Card>
            <TextField
              label="Paid for each share, in US dollars"
              help="Your broker or the company’s announcement says how much. Enter 0 for nothing."
              value={price}
              onChangeText={setPrice}
              keyboardType="decimal-pad"
            />
          </Card>
          <Button label="Continue" busy={start.isBusy || confirm.isBusy} onPress={start.run} />
        </>
      ) : (
        <>
          <Card>
            <AppText variant="heading">
              Close {plural(review.challenge.change.quantity, 'share')} of{' '}
              {review.challenge.change.symbol}
            </AppText>
            <DetailRow
              label="Paid for each share"
              value={money(review.challenge.change.price_per_share)}
            />
            <DetailRow label="Cash you get" value={money(review.challenge.proceeds)} />
            <DetailRow label="Last traded" value={date(review.challenge.change.last_traded_on)} />
            <DetailRow label="Money used" value="Practice money (paper trading)" />
          </Card>
          <AppText tone="muted">This cannot be undone.</AppText>
          {!faceIdIsAvailable && (
            <Notice tone="caution" title="This cannot be confirmed">
              Face ID is not available. Set it up in the Settings app and allow it for this app.
            </Notice>
          )}
          <Button
            label="Close with Face ID"
            busy={confirm.isBusy}
            disabled={!faceIdIsAvailable}
            onPress={() => confirm.run(review)}
          />
          <Button
            label="Go back and change it"
            kind="secondary"
            disabled={confirm.isBusy}
            onPress={() => setReview(null)}
          />
        </>
      )}
    </>
  );
}
