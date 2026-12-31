import { useState } from 'react';
import { Platform, StyleSheet } from 'react-native';

import { AppText, Button, Card, Notice, Screen, TextField } from '@/components';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { useSession } from '@/session';

const PAIR_COMMAND = 'uv run python -m hedgefund.api.cli pair';

export default function PairScreen() {
  const { state, pair } = useSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const [address, setAddress] = useState('');
  const [code, setCode] = useState('');
  const [deviceName, setDeviceName] = useState('My iPhone');
  const { run, isBusy, error } = useAction(pair);
  const earlierMessage = state.status === 'unpaired' ? state.message : null;

  return (
    <Screen title="Connect to your Mac">
      <AppText>
        AI agents on your Mac study stocks and sometimes bring you an idea. You decide what happens,
        and every order uses practice money.
      </AppText>
      {earlierMessage !== null && (
        <Notice tone="caution" title="Please note">
          {earlierMessage}
        </Notice>
      )}
      {!faceIdIsAvailable && (
        <Notice tone="caution" title="Face ID is needed first">
          Only Face ID can approve an order. Set it up in the Settings app and allow it for this
          app, then come back.
        </Notice>
      )}
      <Card>
        <AppText variant="heading">1. Get a code</AppText>
        <AppText>On your Mac, open the project’s backend folder in Terminal and run:</AppText>
        <AppText selectable style={styles.command}>
          {PAIR_COMMAND}
        </AppText>
        <AppText variant="small" tone="muted">
          The code works once, for five minutes.
        </AppText>
      </Card>
      <Card>
        <AppText variant="heading">2. Enter the details</AppText>
        <TextField
          label="Address of your Mac"
          help="The private https address from Tailscale. This phone must be connected to Tailscale too."
          placeholder="https://my-mac.example.ts.net"
          value={address}
          onChangeText={setAddress}
          autoCapitalize="none"
          keyboardType="url"
          textContentType="none"
        />
        <TextField
          label="Pairing code"
          placeholder="ABCDE-FGHJK"
          value={code}
          onChangeText={setCode}
          autoCapitalize="characters"
          autoComplete="off"
          textContentType="none"
        />
        <TextField
          label="Name of this phone"
          help="So that you can recognise it in the list on your Mac."
          value={deviceName}
          onChangeText={setDeviceName}
          maxLength={64}
        />
      </Card>
      {error !== null && (
        <Notice tone="danger" title="Not paired">
          {error}
        </Notice>
      )}
      <Button
        label="Pair this phone"
        hint="Asks for Face ID once, to check the new approval key"
        busy={isBusy}
        disabled={!faceIdIsAvailable}
        onPress={() => run({ address, code, deviceName })}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  command: { fontFamily: Platform.select({ ios: 'Menlo', default: 'monospace' }) },
});
