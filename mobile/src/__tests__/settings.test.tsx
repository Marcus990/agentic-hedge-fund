import { act, screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';
import { Alert, AppState, type AppStateStatus } from 'react-native';

import { KeyVaultError } from '@/signing';
import { contentDigest } from '@/signing/digest';
import { fakeServices, SAVED } from '@/testing/fake-services';
import { NONCE, preferences } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const OTHER_PHONE = '99999999-9999-4999-8999-999999999999';
const ANSWER = { nonce: NONCE, signature: 'signature' };
const EXPIRES = '2026-01-05T14:02:00Z';
const switchState = (isOn: boolean) => ({
  body: { is_on: isOn, changed_at: '2026-01-05T14:00:00Z' },
});

beforeEach(() => {
  mockServices = fakeServices();
  mockServices.mac
    .on('GET /v1/kill-switch', switchState(false))
    .on('GET /v1/preferences', { body: preferences })
    .on('GET /v1/devices', {
      body: [
        { id: SAVED.deviceId, name: 'My iPhone', is_current: true },
        { id: OTHER_PHONE, name: 'Old iPhone', is_current: false },
      ].map((device) => ({ ...device, paired_at: '2026-01-02T10:00:00Z', revoked_at: null })),
    });
});

async function open(path = '/settings') {
  await renderRouter('./src/app', { initialUrl: path });
  return mockServices;
}
const press = async (name: string) => userEvent.press(await screen.findByRole('button', { name }));

const killSwitchChange = { change_id: 7, is_on: false };
const killSwitchChallenge = {
  purpose: 'kill-switch-off',
  nonce: NONCE,
  subject: '7',
  digest: contentDigest(killSwitchChange),
  decision: 'turn-off',
  expires_at: EXPIRES,
  change: killSwitchChange,
};

describe('kill switch', () => {
  test('turns on with one tap and without Face ID', async () => {
    const { mac, vault } = await open();
    await screen.findByText('It is off');
    mac
      .on('POST /v1/kill-switch/on', switchState(true))
      .on('GET /v1/kill-switch', switchState(true));
    await press('Turn on the kill switch');
    expect(await screen.findByText('It is on')).toBeOnTheScreen();
    expect(vault.sign).not.toHaveBeenCalled();
  });

  test('a lost answer is settled by reading the switch', async () => {
    const { mac } = await open();
    await screen.findByText('It is off');
    mac
      .on('POST /v1/kill-switch/on', new Error('lost'))
      .on('GET /v1/kill-switch', switchState(true));
    await press('Turn on the kill switch');
    expect(await screen.findByText('It is on')).toBeOnTheScreen();
    expect(screen.queryByText('The kill switch did not change')).toBeNull();
    expect(mac.count('POST /v1/kill-switch/on')).toBe(1);
  });

  test('says so when it could not be turned on', async () => {
    const { mac } = await open();
    await screen.findByText('It is off');
    mac.on('POST /v1/kill-switch/on', new Error('lost'));
    await press('Turn on the kill switch');
    expect(await screen.findByText('The kill switch did not change')).toBeOnTheScreen();
  });

  test('turns off only after a second look and Face ID', async () => {
    mockServices.mac
      .on('GET /v1/kill-switch', switchState(true))
      .on('POST /v1/kill-switch/off/challenge', { status: 201, body: killSwitchChallenge });
    const { mac, vault } = await open();
    await press('Turn it off…');
    expect(await screen.findByText('Turn off the kill switch?')).toBeOnTheScreen();
    expect(vault.sign).not.toHaveBeenCalled();
    let sent: unknown;
    mac
      .on('POST /v1/kill-switch/off', ({ body }) => {
        sent = body;
        return switchState(false);
      })
      .on('GET /v1/kill-switch', switchState(false));
    await press('Turn off with Face ID');
    expect(await screen.findByText('It is off')).toBeOnTheScreen();
    expect(sent).toEqual(ANSWER);
  });

  test('stays on when the challenge does not add up', async () => {
    mockServices.mac
      .on('GET /v1/kill-switch', switchState(true))
      .on('POST /v1/kill-switch/off/challenge', {
        status: 201,
        body: { ...killSwitchChallenge, subject: '8' },
      });
    await open();
    await press('Turn it off…');
    expect(await screen.findByText(/do not match each other/)).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Turn off with Face ID' })).toBeNull();
  });
});

describe('paired phones', () => {
  test('removes another phone after asking', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    const { mac } = await open();
    mac.on(`DELETE /v1/devices/${OTHER_PHONE}`, { status: 204 });
    expect(await screen.findByText('My iPhone (this phone)')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Remove My iPhone' })).toBeNull();
    await press('Remove Old iPhone');
    expect(mac.count(`DELETE /v1/devices/${OTHER_PHONE}`)).toBe(0);
    await act(async () => alert.mock.calls[0]?.[2]?.[1]?.onPress?.());
    expect(mac.count(`DELETE /v1/devices/${OTHER_PHONE}`)).toBe(1);
    expect(mac.count('GET /v1/devices')).toBe(2);
  });
});

describe('preferences', () => {
  const PUT = 'PUT /v1/preferences';
  const CHALLENGE = 'POST /v1/preferences/challenge';
  const riskier = { ...preferences, limits: { ...preferences.limits, max_position: '0.08' } };
  const challenge = {
    purpose: 'preferences-change',
    nonce: NONCE,
    subject: 'preferences',
    digest: contentDigest(riskier),
    decision: 'apply',
    expires_at: EXPIRES,
    preferences: riskier,
    loosens: ['limits.max_position'],
  };

  async function change(label: string, text: string) {
    const field = await screen.findByLabelText(label);
    await userEvent.clear(field);
    await userEvent.type(field, text);
    await press('Save');
  }

  async function openPreferences() {
    const services = await open();
    await press('Open preferences');
    return services;
  }

  test('saves a safer change without Face ID', async () => {
    const { mac, vault } = await openPreferences();
    let sent: unknown;
    mac.on(PUT, ({ body }) => {
      sent = body;
      return { body: preferences };
    });
    await change('Most in one stock', '4');
    expect(await screen.findByRole('button', { name: 'Open preferences' })).toBeOnTheScreen();
    const limits = { ...preferences.limits, max_position: '0.04' };
    expect(sent).toEqual({ preferences: { ...preferences, limits }, answer: null });
    expect(vault.sign).not.toHaveBeenCalled();
  });

  test('shows a riskier change again and sends exactly what was signed', async () => {
    const { mac } = await openPreferences();
    const sent: unknown[] = [];
    mac
      .on(PUT, ({ body }) => {
        sent.push(body);
        return sent.length === 1
          ? {
              status: 403,
              body: { error: { code: 'signature_required', message: 'x', fields: [] } },
            }
          : { body: riskier };
      })
      .on(CHALLENGE, { status: 201, body: challenge });
    await change('Most in one stock', '8');
    expect(await screen.findByText('This allows more risk')).toBeOnTheScreen();
    expect(screen.getByLabelText('Most in one stock: 8%. Allows more risk.')).toBeOnTheScreen();
    await press('Confirm with Face ID');
    expect(await screen.findByRole('button', { name: 'Open preferences' })).toBeOnTheScreen();
    expect(sent[1]).toEqual({ preferences: riskier, answer: ANSWER });
  });

  test('stops when the Mac answers with a different change', async () => {
    const { mac, vault } = await openPreferences();
    const other = { ...riskier, horizon_years: 40 };
    mac.refuse(PUT, 403, 'signature_required').on(CHALLENGE, {
      status: 201,
      body: { ...challenge, preferences: other, digest: contentDigest(other) },
    });
    await change('Most in one stock', '8');
    expect(await screen.findByText(/do not match each other/)).toBeOnTheScreen();
    expect(vault.sign).not.toHaveBeenCalled();
  });

  test('cancelling Face ID saves nothing', async () => {
    const { mac, vault } = await openPreferences();
    vault.sign.mockRejectedValue(new KeyVaultError('cancelled'));
    mac.refuse(PUT, 403, 'signature_required').on(CHALLENGE, { status: 201, body: challenge });
    await change('Most in one stock', '8');
    await press('Confirm with Face ID');
    expect(await screen.findByText(/Face ID was cancelled/)).toBeOnTheScreen();
    expect(mac.count(PUT)).toBe(1);
  });

  test('marks a field that cannot be read and sends nothing', async () => {
    const { mac } = await openPreferences();
    await change('Smallest order', '1,000');
    expect(
      await screen.findByText('Enter an amount such as 400, without commas.'),
    ).toBeOnTheScreen();
    expect(mac.count(PUT)).toBe(0);
  });

  test('does not send again after a lost answer', async () => {
    const { mac } = await openPreferences();
    mac.on(PUT, new Error('lost'));
    await change('Most in one stock', '4');
    expect(await screen.findByText(/did not confirm this/)).toBeOnTheScreen();
    expect(mac.count(PUT)).toBe(1);
  });
});

describe('privacy in the app switcher', () => {
  const become = (next: AppStateStatus) =>
    act(async () => {
      jest
        .mocked(AppState.addEventListener)
        .mock.calls.filter(([type]) => type === 'change')
        .forEach(([, listener]) => listener(next));
    });

  test('covers the app until it is in front again', async () => {
    await open();
    await become('inactive');
    expect(screen.getByTestId('privacy-shield')).toBeOnTheScreen();
    await become('active');
    expect(screen.queryByTestId('privacy-shield')).toBeNull();
  });

  test('leaves the details visible while Face ID is asked', async () => {
    mockServices.mac
      .on('GET /v1/kill-switch', switchState(true))
      .on('POST /v1/kill-switch/off/challenge', { status: 201, body: killSwitchChallenge });
    const { vault } = await open();
    vault.sign.mockReturnValue(new Promise(() => undefined));
    await press('Turn it off…');
    await press('Turn off with Face ID');
    await become('inactive');
    expect(vault.sign).toHaveBeenCalled();
    expect(screen.queryByTestId('privacy-shield')).toBeNull();
  });
});
