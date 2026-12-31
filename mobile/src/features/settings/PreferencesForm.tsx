import { useCallback, useState } from 'react';

import { asApiError, type PreferencesChallengeView, type PreferencesContentOutput } from '@/api';
import { AppText, Button, Card, Notice, TextField } from '@/components';
import { settingLabel } from '@/features/labels';
import { useAction } from '@/hooks/use-action';
import { usePairedSession, useSession } from '@/session';
import { preferencesMessage } from '@/signing';

import { ConfirmPreferences } from './ConfirmPreferences';
import { FIELDS, parseForm, toForm, type FormErrors } from './preferences-form';

interface PreferencesFormProps {
  initial: PreferencesContentOutput;
  onSaved: () => void;
}

interface Review {
  challenge: PreferencesChallengeView;
  message: Uint8Array;
}

const NOT_CONFIRMED = 'Your Mac did not confirm this. Leave this page and open it again to check.';

export function PreferencesForm({ initial, onSaved }: PreferencesFormProps) {
  const { client } = usePairedSession();
  const { sign } = useSession();
  const [form, setForm] = useState(() => toForm(initial));
  const [errors, setErrors] = useState<FormErrors>({});
  const [review, setReview] = useState<Review | null>(null);

  const save = useAction(
    useCallback(async () => {
      const parsed = parseForm(form);
      setErrors(parsed.ok ? {} : parsed.errors);
      if (!parsed.ok) throw new Error('Some fields need another look.');
      try {
        await client.changePreferences(parsed.preferences, null);
      } catch (reason) {
        const error = asApiError(reason);
        if (error.outcomeIsUnknown) throw new Error(NOT_CONFIRMED);
        if (!error.is('signature_required')) throw error;
        const challenge = await client.challengePreferences(parsed.preferences);
        setReview({ challenge, message: preferencesMessage(challenge, parsed.preferences) });
        return;
      }
      onSaved();
    }, [client, form, onSaved]),
  );

  const confirm = useAction(
    useCallback(
      async ({ challenge, message }: Review) => {
        const signature = await sign(message, 'Allow more risk in the paper account');
        // Used up by now, whatever the answer is. Another attempt needs a new one.
        setReview(null);
        try {
          const answer = { nonce: challenge.nonce, signature };
          await client.changePreferences(challenge.preferences, answer);
        } catch (reason) {
          const error = asApiError(reason);
          throw error.outcomeIsUnknown ? new Error(NOT_CONFIRMED) : error;
        }
        onSaved();
      },
      [client, sign, onSaved],
    ),
  );
  const error = confirm.error ?? save.error;

  return (
    <>
      {error !== null && (
        <Notice tone="danger" title="Not saved">
          {error}
        </Notice>
      )}
      {review !== null ? (
        <ConfirmPreferences
          challenge={review.challenge}
          isBusy={confirm.isBusy}
          onConfirm={() => confirm.run(review)}
          onCancel={() => setReview(null)}
        />
      ) : (
        <>
          <Card>
            {FIELDS.map(({ name, kind, help }) => (
              <TextField
                key={name}
                label={settingLabel(name)}
                help={help}
                error={errors[name]}
                value={form[name]}
                onChangeText={(text) => setForm((current) => ({ ...current, [name]: text }))}
                autoCapitalize={kind === 'symbols' ? 'characters' : 'none'}
                keyboardType={
                  kind === 'symbols' || kind === 'words' ? 'default' : 'numbers-and-punctuation'
                }
              />
            ))}
          </Card>
          <AppText tone="muted">
            Safer changes are saved at once. Anything that allows more risk is shown again and needs
            Face ID.
          </AppText>
          <Button label="Save" busy={save.isBusy || confirm.isBusy} onPress={() => save.run()} />
        </>
      )}
    </>
  );
}
