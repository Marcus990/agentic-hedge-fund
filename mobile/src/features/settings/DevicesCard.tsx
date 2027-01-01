import { useCallback } from 'react';
import { Alert, StyleSheet, View } from 'react-native';

import type { DeviceView } from '@/api';
import { AppText, Button, Card, Notice, ResourceView } from '@/components';
import { date } from '@/format';
import { useAction } from '@/hooks/use-action';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';
import { space } from '@/theme';

/** Phones that can still act. Removed ones are only history, so they are left out. */
export function DevicesCard() {
  const { client } = usePairedSession();
  const resource = useResource(client.devices);
  const { refresh } = resource;
  const revoke = useCallback(
    // A second removal changes nothing, so reading the list afterwards is always enough.
    (id: string) => client.revokeDevice(id).finally(refresh),
    [client, refresh],
  );
  const { run, isBusy, error } = useAction(revoke);

  const confirm = ({ id, name }: DeviceView) =>
    Alert.alert(`Remove ${name}?`, 'It can no longer see or approve anything.', [
      { text: 'Keep it', style: 'cancel' },
      { text: 'Remove', style: 'destructive', onPress: () => run(id) },
    ]);

  return (
    <Card>
      <AppText variant="heading">Paired phones</AppText>
      <ResourceView resource={resource}>
        {(devices) =>
          devices
            .filter((device) => device.revoked_at === null)
            .map((device) => (
              <View key={device.id} style={styles.device}>
                <AppText variant="strong">
                  {device.name}
                  {device.is_current && ' (this phone)'}
                </AppText>
                <AppText variant="small" tone="muted">
                  Paired on {date(device.paired_at)}
                </AppText>
                {!device.is_current && (
                  <Button
                    label={`Remove ${device.name}`}
                    kind="secondary"
                    busy={isBusy}
                    onPress={() => confirm(device)}
                  />
                )}
              </View>
            ))
        }
      </ResourceView>
      {error !== null && (
        <Notice tone="caution" title="Check the list again">
          {error}
        </Notice>
      )}
    </Card>
  );
}

const styles = StyleSheet.create({ device: { gap: space.xs, paddingVertical: space.xs } });
