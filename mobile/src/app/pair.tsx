import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Platform, StyleSheet } from 'react-native';

import { AppText, Button, Card, Notice, Screen, TextField } from '@/components';
import { useAction } from '@/hooks/use-action';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';
import { useSession } from '@/session';

const PAIR_COMMAND = 'uv run python -m hedgefund pair';

interface Details {
  address: string;
  code: string;
}

/**
 * A scanned code opens this screen with the details in the link. Any app or web
 * page can open such a link, so it only fills in the form for the owner to check.
 */
export default function PairScreen() {
  const link = useLocalSearchParams<{ address?: string; code?: string }>();
  const details = { address: asText(link.address), code: asText(link.code) };
  return <PairForm key={JSON.stringify(details)} scanned={details} />;
}

/** A link can repeat a parameter, whatever its type says. */
function asText(parameter: unknown): string {
  return typeof parameter === 'string' ? parameter : '';
}

function PairForm({ scanned }: { scanned: Details }) {
  const { state, pair } = useSession();
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const [address, setAddress] = useState(scanned.address);
  const [code, setCode] = useState(scanned.code);
  const [deviceName, setDeviceName] = useState('My iPhone');
  const { run, isBusy, error } = useAction(pair);
  const isScanned = scanned.address !== '' || scanned.code !== '';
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
          Then point this iPhone’s camera at the square code. It works once, for five minutes.
        </AppText>
      </Card>
      <Card>
        <AppText variant="heading">2. Check the details</AppText>
        {isScanned && (
          <Notice tone="info" title="Filled in from a link">
            Pair only if you have just scanned the code on your own Mac and this is its address.
          </Notice>
        )}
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
