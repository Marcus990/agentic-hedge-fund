import { AppText, Button, Card, Notice, Screen } from '@/components';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { usePairedSession, useSession } from '@/session';

export default function ConnectionScreen() {
  const { unpair } = useSession();
  const { baseUrl, isRevoked } = usePairedSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const { run, isBusy, error } = useAction(unpair);
  return (
    <Screen title="Your Mac">
      {isRevoked && (
        <Notice tone="caution" title="This phone is no longer paired">
          Your Mac does not accept it any more. Unpair it here, then pair it again.
        </Notice>
      )}
      {!faceIdIsAvailable && (
        <Notice tone="caution" title="Approvals are off">
          Face ID is not available. Set it up in the Settings app and allow it for this app.
        </Notice>
      )}
      <Card>
        <AppText variant="heading">Paired</AppText>
        <AppText selectable>{baseUrl}</AppText>
        <Button label="Unpair this phone" kind="secondary" busy={isBusy} onPress={run} />
      </Card>
      {error !== null && (
        <Notice tone="danger" title="This phone was not unpaired">
          {error}
        </Notice>
      )}
    </Screen>
  );
}
