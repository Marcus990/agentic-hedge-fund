import { screen, userEvent, waitFor } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import type { ModelsView } from '@/api';
import { fakeServices } from '@/testing/fake-services';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const astra = 'codex:gpt-6.3-astra';
const opus = 'plan:claude-opus-5-6';
const view: ModelsView = {
  options: [astra, opus],
  default: null,
  agents: [
    { agent: 'skeptic', model: astra, custom: false },
    { agent: 'portfolio_manager', model: opus, custom: true },
  ],
};
const sent: unknown[] = [];
beforeEach(() => {
  sent.length = 0;
  mockServices = fakeServices();
  mockServices.mac.on('GET /v1/models', { body: view }).on('PUT /v1/models', ({ body }) => {
    sent.push(body);
    return { body: view };
  });
});

async function open(name: RegExp) {
  await renderRouter('./src/app', { initialUrl: '/models' });
  await userEvent.press(await screen.findByRole('button', { name }));
}

test('changes only the Short Desk', async () => {
  await open(/Short Desk, GPT-6.3 Astra/);
  expect(screen.getByRole('radio', { name: 'Follow team default' })).toBeChecked();
  await userEvent.press(screen.getByRole('radio', { name: 'Claude Opus 5.6' }));
  await waitFor(() => expect(sent).toEqual([{ agent: 'skeptic', model: opus }]));
});

test('returns one custom choice to the default', async () => {
  await open(/Portfolio Manager, Claude Opus/);
  expect(screen.getByRole('radio', { name: 'Claude Opus 5.6' })).toBeChecked();
  await userEvent.press(screen.getByRole('radio', { name: 'Follow team default' }));
  await waitFor(() => expect(sent).toEqual([{ agent: 'portfolio_manager', model: null }]));
});

test('sets a team default', async () => {
  await open(/Team default/);
  await userEvent.press(screen.getByRole('radio', { name: 'GPT-6.3 Astra' }));
  await waitFor(() => expect(sent).toEqual([{ agent: null, model: astra }]));
});

test('reports a failed save', async () => {
  mockServices.mac.refuse('PUT /v1/models', 422, 'invalid_model_choice', 'Unavailable.');
  await open(/Team default/);
  await userEvent.press(screen.getByRole('radio', { name: 'GPT-6.3 Astra' }));
  expect(await screen.findByText('Unavailable.')).toBeOnTheScreen();
});
