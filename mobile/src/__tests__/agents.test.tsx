import { act, fireEvent, screen, userEvent, within } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import type { TeamActivity } from '@/api';
import { fakeServices } from '@/testing/fake-services';
import { run, team } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const TEAM = 'GET /v1/runs/latest/activity';
const press = async (name: string | RegExp) =>
  userEvent.press(await screen.findByRole('button', { name }));

async function open(activity: TeamActivity = team, initialUrl = '/agents') {
  mockServices = fakeServices();
  mockServices.mac.on(TEAM, { body: activity });
  if (activity.outcome === null) {
    mockServices.mac.refuse('GET /v1/runs/latest', 404, 'run_not_found');
  } else {
    mockServices.mac.on('GET /v1/runs/latest', { body: run });
  }
  await renderRouter('./src/app', { initialUrl });
}

async function openMap(activity?: TeamActivity) {
  await open(activity);
  await fireEvent(await screen.findByTestId('agent-map'), 'layout', {
    nativeEvent: { layout: { width: 360, height: 0, x: 0, y: 0 } },
  });
}

test('the map leads to an agent, its data and what it found', async () => {
  await openMap();
  expect(screen.getByText(/^Last run/)).toBeOnTheScreen();
  await press('Fundamental Research, done, 1 answer');
  await press('See its work');
  expect(await screen.findByText('35 facts')).toBeOnTheScreen();
  expect(screen.getByText('Solid accounts')).toBeOnTheScreen();
  await press(/^SEC/);
  expect(await screen.findByText('12 new, 12 read, 0 unreadable')).toBeOnTheScreen();
  expect(screen.getByText('Who Reads It')).toBeOnTheScreen();
});

test('a problem with a source is said in words', async () => {
  await openMap();
  expect(
    screen.getByRole('button', { name: 'Short sales (FINRA), had a problem' }),
  ).toBeOnTheScreen();
});

test('follows a run while it is going', async () => {
  const working: TeamActivity = {
    ...team,
    outcome: 'running',
    finished_at: null,
    current_step: 'skeptic',
    agents: team.agents.map((agent) =>
      agent.agent === 'skeptic' ? { ...agent, state: 'working', symbol: 'ACME' } : agent,
    ),
  };
  await openMap(working);
  expect(screen.getByText('Live · Short Desk')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Short Desk, working now, ACME' })).toBeOnTheScreen();
  mockServices.mac.on(TEAM, { body: team });
  await act(async () => jest.advanceTimersByTime(3_200));
  expect(await screen.findByText(/^Last run/)).toBeOnTheScreen();
});

test('the map is there before the first run', async () => {
  await open({ ...team, outcome: null, started_at: null, finished_at: null });
  expect(await screen.findByText('The team has not run yet')).toBeOnTheScreen();
});

test('the skeptic shows its case for each company', async () => {
  await open(team, '/agent/skeptic');
  expect(await screen.findByText('Growth is slowing down')).toBeOnTheScreen();
  expect(screen.getByText('Other agents')).toBeOnTheScreen();
});

test('a source says who publishes it, what it costs and where to look', async () => {
  await open(team, '/source/sec');
  expect(
    await screen.findByLabelText('Comes from: The SEC, which oversees US markets'),
  ).toBeOnTheScreen();
  expect(screen.getByLabelText('Cost: Free')).toBeOnTheScreen();
  expect(screen.getByRole('link', { name: 'Open www.sec.gov' })).toBeOnTheScreen();
});

test('a source without a public page has no link', async () => {
  await open(team, '/source/creator');
  expect(await screen.findByLabelText('Comes from: You')).toBeOnTheScreen();
  expect(screen.queryByRole('link')).toBeNull();
});

test('a tap explains a box and shows its path, and a tap on the path moves on', async () => {
  await openMap();
  await press('Fundamental Research, done, 1 answer');
  expect(await screen.findByText(/how good the business is/)).toBeOnTheScreen();
  expect(
    screen.getByText('A share is a piece of a business, so this counts the most.'),
  ).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'SEC, 35 facts' })).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Short Desk, 1 answer' })).toBeOnTheScreen();

  const path = screen.getByTestId('path-map');
  await fireEvent(path, 'layout', {
    nativeEvent: { layout: { width: 360, height: 176, x: 0, y: 0 } },
  });
  expect(within(path).queryByRole('button', { name: /^Short sales/ })).toBeNull();
  await userEvent.press(within(path).getByRole('button', { name: /^Filing with/ }));
  expect(await screen.findByLabelText(/^Comes from: The SEC/)).toBeOnTheScreen();

  await press('Close');
  expect(screen.queryByText(/^Company reports/)).toBeNull();
});

test.each([
  ['Risk Management, had nothing to do', 'See your limits'],
  ['You, had nothing to do', 'See your ideas'],
])('the end of the map is explained too: %s', async (name, more) => {
  await openMap();
  await press(name);
  expect(await screen.findByRole('button', { name: more })).toBeOnTheScreen();
  await fireEvent.press(screen.getByTestId('shade', { includeHiddenElements: true }));
  expect(screen.queryByRole('button', { name: more })).toBeNull();
});
