import { act, fireEvent, screen, userEvent } from '@testing-library/react-native';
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
  await press('Fundamental research, done, 1 answer');
  expect(await screen.findByText('35 facts')).toBeOnTheScreen();
  expect(screen.getByText('Solid accounts')).toBeOnTheScreen();
  await press(/^SEC/);
  expect(await screen.findByText('12 new, 12 read, 0 unreadable')).toBeOnTheScreen();
  expect(screen.getByText('Who reads it')).toBeOnTheScreen();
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
  expect(screen.getByText('Live · short desk')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Short desk, working now, ACME' })).toBeOnTheScreen();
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

test('a source made on the Mac has no page to open', async () => {
  await open(team, '/source/valuation');
  expect(await screen.findByLabelText(/^Comes from: Your Mac/)).toBeOnTheScreen();
  expect(screen.queryByRole('link')).toBeNull();
});
