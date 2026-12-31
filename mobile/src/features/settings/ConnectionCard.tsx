import { AppText, Button, Card, Notice } from '@/components';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { usePairedSession, useSession } from '@/session';

export function ConnectionCard() {
  const { unpair } = useSession();
  const { baseUrl } = usePairedSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const { run, isBusy, error } = useAction(unpair);
  return (
    <Card>
      <AppText variant="heading">Connection</AppText>
      <AppText>This phone is paired with your Mac at:</AppText>
      <AppText selectable>{baseUrl}</AppText>
      {!faceIdIsAvailable && (
        <Notice tone="caution" title="Approvals are off">
          Face ID is not available. Set it up in the Settings app and allow it for this app.
        </Notice>
      )}
      {error !== null && (
        <Notice tone="danger" title="This phone was not unpaired">
          {error}
        </Notice>
      )}
      <Button
        label="Unpair this phone"
        kind="secondary"
        hint="Deletes the approval key and the connection from this phone"
        busy={isBusy}
        onPress={run}
      />
    </Card>
  );
}
