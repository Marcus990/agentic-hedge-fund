import { screen, userEvent, waitFor } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import type { InfluenceView } from '@/api';
import { fakeServices } from '@/testing/fake-services';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const dial = { level: 'high', default: 'high', why: 'It works.', can_turn_off: true } as const;
const influence: InfluenceView = {
  agents: [{ ...dial, name: 'fundamentals', study: 'https://example.com/study' }],
  sources: [
    { ...dial, name: 'sec', study: null, can_turn_off: false },
    { ...dial, name: 'news', study: null, level: 'high', default: 'low' },
  ],
};
const PUT = 'PUT /v1/influence';
let sent: unknown[] = [];

beforeEach(() => {
  mockServices = fakeServices();
  sent = [];
  mockServices.mac.on('GET /v1/influence', { body: influence }).on(PUT, ({ body }) => {
    sent.push(body);
    return { body: influence };
  });
});
const open = () => renderRouter('./src/app', { initialUrl: '/influence' });
const choice = (name: string) => screen.findByRole('radio', { name });

test('one tap saves a level together with the other choices', async () => {
  await open();
  await userEvent.press(await choice('Fundamentals: Low'));
  await waitFor(() =>
    expect(sent).toEqual([
      {
        agents: [{ name: 'fundamentals', level: 'low' }],
        sources: [{ name: 'news', level: 'high' }],
      },
    ]),
  );
});

test('shows the level, the suggestion and the reason', async () => {
  await open();
  expect(await choice('News: High')).toBeChecked();
  expect(await choice('News: Low, suggested')).not.toBeChecked();
  await userEvent.press(screen.getByRole('button', { name: 'Fundamentals' }));
  expect(screen.getByText('High is suggested. It works.')).toBeOnTheScreen();
  expect(screen.getByRole('link', { name: 'Open the study' })).toBeOnTheScreen();
});

test('offers no way to turn company filings off', async () => {
  await open();
  await choice('SEC: High, suggested');
  expect(screen.queryByRole('radio', { name: 'SEC: Off' })).toBeNull();
});

test('goes back to every suggestion', async () => {
  await open();
  await userEvent.press(await screen.findByRole('button', { name: 'Use what studies suggest' }));
  await waitFor(() => expect(sent).toEqual([{ agents: [], sources: [] }]));
});

test('says so when a change was not saved', async () => {
  mockServices.mac.refuse(PUT, 422, 'influence_not_possible', 'The team needs filings.');
  await open();
  await userEvent.press(await choice('Fundamentals: Off'));
  expect(await screen.findByText('This was not saved')).toBeOnTheScreen();
  expect(screen.getByText('The team needs filings.')).toBeOnTheScreen();
});
