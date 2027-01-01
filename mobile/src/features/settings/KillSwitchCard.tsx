import { useCallback, useState } from 'react';

import { asApiError, type ApiClient, type KillSwitchChallengeView } from '@/api';
import { AppText, Button, Card, Notice, ResourceView } from '@/components';
import { dateTime } from '@/format';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession, useSession } from '@/session';
import { killSwitchOffMessage } from '@/signing';

interface Review {
  challenge: KillSwitchChallengeView;
  message: Uint8Array;
}

/** Turning it on takes one tap. Turning it off needs a second look and Face ID. */
export function KillSwitchCard() {
  const { client } = usePairedSession();
  const { sign } = useSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const resource = useResource(client.killSwitch);
  const { refresh } = resource;
  const [review, setReview] = useState<Review | null>(null);

  const turnOn = useAction(
    useCallback(
      () => sendAndRead(client, () => client.turnKillSwitchOn(), true).finally(refresh),
      [client, refresh],
    ),
  );
  const startTurningOff = useAction(
    useCallback(async () => {
      const challenge = await client.challengeKillSwitchOff();
      setReview({ challenge, message: killSwitchOffMessage(challenge) });
    }, [client]),
  );
  const turnOff = useAction(
    useCallback(
      async ({ challenge, message }: Review) => {
        const signature = await sign(message, 'Turn off the kill switch');
        // Used up by now, whatever the answer is. Another attempt needs a new one.
        setReview(null);
        await sendAndRead(
          client,
          () => client.turnKillSwitchOff({ nonce: challenge.nonce, signature }),
          false,
        ).finally(refresh);
      },
      [client, sign, refresh],
    ),
  );
  const error = turnOn.error ?? startTurningOff.error ?? turnOff.error;

  return (
    <Card>
      <AppText variant="heading">Kill switch</AppText>
      <AppText tone="muted">
        Blocks every order and cancels the ones not sent yet. It cannot call back a sent order.
      </AppText>
      <ResourceView resource={resource}>
        {({ is_on: isOn, changed_at: changedAt }) => (
          <>
            <AppText variant="strong" tone={isOn ? 'caution' : 'text'}>
              {isOn ? 'It is on' : 'It is off'}
            </AppText>
            {changedAt !== null && (
              <AppText variant="small" tone="muted">
                Since {dateTime(changedAt)}
              </AppText>
            )}
            {!isOn && (
              <Button
                label="Turn on the kill switch"
                kind="danger"
                busy={turnOn.isBusy}
                onPress={() => turnOn.run()}
              />
            )}
            {isOn && review === null && (
              <Button
                label="Turn it off…"
                kind="secondary"
                hint="Asks for Face ID on the next step"
                busy={startTurningOff.isBusy || turnOff.isBusy}
                disabled={!faceIdIsAvailable}
                onPress={() => startTurningOff.run()}
              />
            )}
            {isOn && review !== null && (
              <>
                <Notice tone="caution" title="Turn off the kill switch?">
                  Orders can then be approved and sent again.
                </Notice>
                <Button
                  label="Turn off with Face ID"
                  busy={turnOff.isBusy}
                  disabled={!faceIdIsAvailable}
                  onPress={() => turnOff.run(review)}
                />
                <Button label="Leave it on" kind="secondary" onPress={() => setReview(null)} />
              </>
            )}
          </>
        )}
      </ResourceView>
      {error !== null && (
        <Notice tone="danger" title="The kill switch did not change">
          {error}
        </Notice>
      )}
    </Card>
  );
}

/** Reports a failure only if the switch is not in the wanted state afterwards. */
async function sendAndRead(client: ApiClient, send: () => Promise<unknown>, wanted: boolean) {
  try {
    await send();
  } catch (reason) {
    const error = asApiError(reason);
    if (!error.outcomeIsUnknown) throw error;
    const isOn = await client.killSwitch().then(
      (state) => state.is_on,
      () => null,
    );
    if (isOn !== wanted) throw error;
  }
}
