import { act, screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';
import { AppState, Linking } from 'react-native';

import { fakeServices } from '@/testing/fake-services';
import { portfolio, research, run, runSummary, team, ticket, today } from '@/testing/fixtures';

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
    .on('GET /v1/portfolio', { body: portfolio })
    .on('GET /v1/runs/latest/activity', { body: team })
    .on(`GET /v1/pitches/${research.pitch.id}`, { body: details })
    .on(`GET /v1/tickets/${ticket().order.id}`, { body: ticket() });
  await renderRouter('./src/app');
  return mockServices;
}

test('a day without ideas looks normal', async () => {
  await openToday({ ...today, ideas: [] });
  expect(await screen.findByText('No new ideas')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
});

test.each([
  ['running', 'The team is working'],
  ['cut_short', 'The research was cut short'],
  ['stopped', 'The research stopped early'],
])('a run that is %s does not look like a quiet day', async (outcome, title) => {
  const latest = { ...runSummary, outcome, companies: 5, undecided: 2 };
  await openToday({ ...today, ideas: [], latest_run: latest });
  expect(await screen.findByText(title)).toBeOnTheScreen();
  expect(screen.queryByText('No new ideas')).toBeNull();
});

test('says so when the team has never run', async () => {
  await openToday({ ...today, ideas: [], latest_run: null });
  expect(await screen.findByText('No research yet')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'See the research' })).toBeNull();
});

test('shows what each agent said, and which ones gave no usable answer', async () => {
  const { mac } = await openToday({ ...today, ideas: [] });
  const [acme] = run.companies;
  const gaps = [{ agent: 'skeptic', reason: 'failed_checks' }];
  const undecided = { ...acme, symbol: 'OTHER', company_name: null, skeptic_memo: null, gaps };
  const body = { ...run, outcome: 'cut_short', companies: [acme, undecided] };
  mac.on('GET /v1/runs/latest', { body });
  await userEvent.press(await screen.findByRole('button', { name: 'See the research' }));
  expect(await screen.findByText(/Research, not advice to buy/)).toBeOnTheScreen();
  expect(
    screen.getByRole('button', { name: /Acme Tools.*Growth is slowing down.*4 out of 5/ }),
  ).toBeOnTheScreen();
  await userEvent.press(screen.getByRole('button', { name: /^OTHER. No decision reached/ }));
  await userEvent.press(
    await screen.findByRole('button', { name: 'Short desk: no answer to use' }),
  );
  expect(screen.getByText(/did not pass the fact checks/)).toBeOnTheScreen();
});

test('a company page has its profits, scores and the case against it', async () => {
  const { mac } = await openToday({ ...today, ideas: [] });
  const [acme] = run.companies;
  const memo = { ...acme!.skeptic_memo!, strongest_case: 'Debt is 2.5 times equity. Sales fell.' };
  mac.on('GET /v1/runs/latest', {
    body: { ...run, companies: [{ ...acme, skeptic_memo: memo }] },
  });
  await userEvent.press(await screen.findByRole('button', { name: 'See the research' }));
  await userEvent.press(await screen.findByRole('button', { name: /^Acme Tools.*Debt is/ }));
  expect(await screen.findByLabelText('2024: loss of $45M')).toBeOnTheScreen();
  expect(screen.getByLabelText('2025: profit of $310M')).toBeOnTheScreen();
  expect(screen.getByText('Debt is 2.5 times equity.')).toBeOnTheScreen();
  expect(screen.queryByText('Sales fell.')).toBeNull();
  await userEvent.press(screen.getByRole('button', { name: 'Read the full case' }));
  expect(screen.getByText('Sales fell.')).toBeOnTheScreen();
  await userEvent.press(screen.getByRole('button', { name: 'Fundamental research: 4 out of 5' }));
  expect(screen.getByText('Warning: One weak quarter')).toBeOnTheScreen();
});

test('a headline comes first, and the whole case is one tap away', async () => {
  const { mac } = await openToday({ ...today, ideas: [] });
  const [acme] = run.companies;
  const memo = { ...acme!.skeptic_memo!, headline: 'Growth may not last' };
  mac.on('GET /v1/runs/latest', { body: { ...run, companies: [{ ...acme, skeptic_memo: memo }] } });
  await userEvent.press(await screen.findByRole('button', { name: 'See the research' }));
  await userEvent.press(await screen.findByRole('button', { name: /Growth may not last/ }));
  expect(await screen.findByText('The case against')).toBeOnTheScreen();
  expect(screen.queryByText('Growth is slowing down')).toBeNull();
  await userEvent.press(screen.getByRole('button', { name: 'Read the full case' }));
  expect(screen.getByText('Growth is slowing down')).toBeOnTheScreen();
});

test('names the step at which the research stopped', async () => {
  const { mac } = await openToday({ ...today, ideas: [] });
  const stopped = { outcome: 'stopped', stopped_at: 'prices', stopped_because: 'no answer' };
  mac.on('GET /v1/runs/latest', { body: { ...run, ...stopped, companies: [] } });
  await userEvent.press(await screen.findByRole('button', { name: 'See the research' }));
  expect(await screen.findByText('It stopped at “prices”')).toBeOnTheScreen();
  expect(screen.getByText('no answer')).toBeOnTheScreen();
  expect(screen.getByText('No company has been studied in this run.')).toBeOnTheScreen();
});

test('shows the real time at which an order closes', async () => {
  await openToday();
  expect(await screen.findByText(/Open until Mon.*Jan.*5.*4:00/)).toBeOnTheScreen();
});

test('an idea shows both sides, the skeptic, the unknowns and its size', async () => {
  await openToday();
  await userEvent.press(await screen.findByRole('button', { name: /^Review Acme/ }));
  expect(await screen.findByText('The case for')).toBeOnTheScreen();
  expect(screen.getByText('The case against')).toBeOnTheScreen();
  expect(screen.getByText('Growth is slowing down')).toBeOnTheScreen();
  await openSection('Evidence for it');
  expect(screen.getByText(/Margins rose/)).toBeOnTheScreen();
  await openSection('Evidence against it');
  expect(screen.getByText(/A rival cut its prices/)).toBeOnTheScreen();
  await openSection('What nobody knows yet');
  await openSection('Size and plan');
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
  await userEvent.press(screen.getByRole('button', { name: /^Review Acme/ }));
  expect(await screen.findByText('The case for')).toBeOnTheScreen();
  expect(screen.getAllByText(/The sector limit is reached/).length).toBeGreaterThan(0);
  expect(screen.queryByRole('button', { name: 'Review the order' })).toBeNull();
});

test('an order without a written idea can still be reviewed', async () => {
  await openToday({ ...today, ideas: [{ pitch: null, ticket: ticket(), blocked_because: [] }] });
  expect(await screen.findByRole('button', { name: 'Review ACME' })).toBeOnTheScreen();
});

test('says that the kill switch is on', async () => {
  await openToday({ ...today, kill_switch_is_on: true });
  expect(await screen.findByText('The kill switch is on')).toBeOnTheScreen();
});

test('keeps old data, marked as old, while the Mac cannot be reached', async () => {
  const { mac } = await openToday();
  await screen.findByText('Acme Tools');
  mac.on('GET /v1/today', new Error('offline'));
  await returnToApp();
  expect(mac.count('GET /v1/today')).toBe(2);
  expect(await screen.findByText(/Not up to date. Loaded/)).toBeOnTheScreen();
  expect(screen.getByText('Acme Tools')).toBeOnTheScreen();
  mac.on('GET /v1/today', { body: { ...today, ideas: [] } });
  await userEvent.press(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByText('No new ideas')).toBeOnTheScreen();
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

async function openSection(name: string) {
  await userEvent.press(await screen.findByRole('button', { name }));
}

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
  await userEvent.press(await screen.findByRole('button', { name: /^Review Acme/ }));
  await openSection('Evidence against it');
  await openSection('Evidence for it');
  expect(screen.getByText(/Source: new_source/)).toBeOnTheScreen();
  await userEvent.press(screen.getByRole('link', { name: /Filing with the US regulator/ }));
  expect(open).toHaveBeenCalledWith('https://www.sec.gov/filing');
});

test('only web pages become links', async () => {
  const [source] = research.sources;
  const unsafe = { ...research, sources: [{ ...source!, url: 'tel:123' }] };
  await openToday(today, unsafe);
  await userEvent.press(await screen.findByRole('button', { name: /^Review Acme/ }));
  await openSection('Evidence for it');
  expect(screen.getByText(/Filing with the US regulator/)).toBeOnTheScreen();
  expect(screen.queryByRole('link')).toBeNull();
});
