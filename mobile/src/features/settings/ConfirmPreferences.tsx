import type { PreferencesChallengeView } from '@/api';
import { AppText, Button, Card, DetailRow, Notice } from '@/components';
import { settingLabel } from '@/features/labels';
import { useFaceIdIsAvailable } from '@/hooks/use-face-id';

import { FIELDS, toForm } from './preferences-form';

interface ConfirmPreferencesProps {
  challenge: PreferencesChallengeView;
  isBusy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

const UNITS = { percent: '%', money: ' US dollars', count: '', symbols: '', words: '' } as const;

/** Everything that gets signed, from the challenge and not from the form. */
export function ConfirmPreferences({
  challenge,
  isBusy,
  onConfirm,
  onCancel,
}: ConfirmPreferencesProps) {
  const faceIdIsAvailable = useFaceIdIsAvailable();
  const values = toForm(challenge.preferences);
  return (
    <>
      <Notice tone="caution" title="This allows more risk">
        {challenge.loosens.map((name) => (
          <AppText key={name}>• {settingLabel(name)}</AppText>
        ))}
      </Notice>
      <Card>
        <AppText variant="heading">All settings after this change</AppText>
        {FIELDS.map(({ name, kind }) => (
          <DetailRow
            key={name}
            label={settingLabel(name)}
            value={values[name] === '' ? 'None' : `${values[name]}${UNITS[kind]}`}
            explanation={challenge.loosens.includes(name) ? 'Allows more risk.' : undefined}
          />
        ))}
      </Card>
      {!faceIdIsAvailable && (
        <Notice tone="caution" title="This cannot be confirmed">
          Face ID is not available. Set it up in the Settings app and allow it for this app.
        </Notice>
      )}
      <Button
        label="Confirm with Face ID"
        busy={isBusy}
        disabled={!faceIdIsAvailable}
        onPress={onConfirm}
      />
      <Button label="Go back and change it" kind="secondary" disabled={isBusy} onPress={onCancel} />
    </>
  );
}
