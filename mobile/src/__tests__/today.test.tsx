import { act, screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';
import { AppState, Linking } from 'react-native';

import { fakeServices } from '@/testing/fake-services';
import { research, ticket, today } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

async function openToday(body: unknown = today, details = research) {
  mockServices = fakeServices();
  mockServices.mac
    .on('GET /v1/today', { body })
    .on(`GET /v1/pitches/${research.pitch.id}`, { body: details })
    .on(`GET /v1/tickets/${ticket().order.id}`, { body: ticket() });
  await renderRouter('./src/app');
  return mockServices;
}

test('a day without ideas looks normal', async () => {
  await openToday({ ideas: [], kill_switch_is_on: false });
  expect(await screen.findByText('Nothing new today')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
});

test('shows the real time at which an order closes', async () => {
  await openToday();
  expect(await screen.findByText(/Open until Mon.*Jan.*5.*4:00/)).toBeOnTheScreen();
});

test('an idea shows both sides, the skeptic, the unknowns and its size', async () => {
  await openToday();
  await userEvent.press(await screen.findByRole('button', { name: 'Read the idea' }));
  expect(await screen.findByText(/Margins rose/)).toBeOnTheScreen();
  expect(screen.getByText('Evidence against it')).toBeOnTheScreen();
  expect(screen.getByText(/A rival cut its prices/)).toBeOnTheScreen();
  expect(screen.getByText('Growth is slowing down')).toBeOnTheScreen();
  expect(screen.getByText(/Who the largest customer is/)).toBeOnTheScreen();
  expect(screen.getByLabelText(/Suggested size: 4.5% of the account/)).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Review the order' })).toBeOnTheScreen();
});

test('an idea that the rules stopped has nothing to approve', async () => {
  const reasons = ['The sector limit is reached.'];
  const idea = { pitch: research.pitch, ticket: null, blocked_because: reasons };
  await openToday({ ...today, ideas: [idea] }, { ...research, blocked_because: reasons });
  expect(await screen.findByText('Stopped by the safety rules')).toBeOnTheScreen();
  expect(screen.getByText(/The sector limit is reached/)).toBeOnTheScreen();
  await userEvent.press(screen.getByRole('button', { name: 'Read the idea' }));
  expect(await screen.findByText('The idea')).toBeOnTheScreen();
  expect(screen.getAllByText(/The sector limit is reached/).length).toBeGreaterThan(0);
  expect(screen.queryByRole('button', { name: 'Review the order' })).toBeNull();
});

test('an order without a written idea can still be reviewed', async () => {
  await openToday({ ...today, ideas: [{ pitch: null, ticket: ticket(), blocked_because: [] }] });
  expect(await screen.findByRole('button', { name: 'Review the order' })).toBeOnTheScreen();
});

test('says that the kill switch is on', async () => {
  await openToday({ ...today, kill_switch_is_on: true });
  expect(await screen.findByText('The kill switch is on')).toBeOnTheScreen();
});

test('keeps old data, marked as old, while the Mac cannot be reached', async () => {
  const { mac } = await openToday();
  await screen.findByText(/Acme Tools/);
  mac.on('GET /v1/today', new Error('offline'));
  await returnToApp();
  expect(mac.requests).toEqual(['GET /v1/today', 'GET /v1/today']);
  expect(await screen.findByText(/Not up to date. Loaded/)).toBeOnTheScreen();
  expect(screen.getByText(/Acme Tools/)).toBeOnTheScreen();
  mac.on('GET /v1/today', { body: { ideas: [], kill_switch_is_on: false } });
  await userEvent.press(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByText('Nothing new today')).toBeOnTheScreen();
  expect(screen.queryByText(/Not up to date/)).toBeNull();
});

test('says that there is no connection when nothing was loaded yet', async () => {
  mockServices = fakeServices();
  await renderRouter('./src/app');
  expect(await screen.findByText('No connection to your Mac')).toBeOnTheScreen();
});

test('a revoked phone is told what to do', async () => {
  mockServices = fakeServices();
  mockServices.mac.refuse('GET /v1/today', 401, 'unauthorized');
  await renderRouter('./src/app');
  // Every tab says it, because the person may be on any of them.
  expect(await screen.findAllByText(/Open Settings, unpair this phone/)).not.toHaveLength(0);
});

/** What iOS reports when the app comes back to the front. */
async function returnToApp() {
  const listeners = jest.mocked(AppState.addEventListener).mock.calls;
  await act(async () => {
    listeners.filter(([type]) => type === 'change').forEach(([, listener]) => listener('active'));
  });
}

test('evidence names its source and links to it', async () => {
  const open = jest.spyOn(Linking, 'openURL').mockResolvedValue();
  await openToday();
  await userEvent.press(await screen.findByRole('button', { name: 'Read the idea' }));
  expect(await screen.findByText(/Source: new_source/)).toBeOnTheScreen();
  await userEvent.press(screen.getByRole('link', { name: /Filing with the US regulator/ }));
  expect(open).toHaveBeenCalledWith('https://www.sec.gov/filing');
});

test('only web pages become links', async () => {
  const [source] = research.sources;
  const unsafe = { ...research, sources: [{ ...source!, url: 'tel:123' }] };
  await openToday(today, unsafe);
  await userEvent.press(await screen.findByRole('button', { name: 'Read the idea' }));
  expect(await screen.findByText(/Filing with the US regulator/)).toBeOnTheScreen();
  expect(screen.queryByRole('link')).toBeNull();
});
