import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { fakeServices } from '@/testing/fake-services';
import { order, research } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

beforeEach(() => {
  mockServices = fakeServices();
});

async function open(path: string) {
  await renderRouter('./src/app', { initialUrl: path });
  return mockServices;
}

describe('Portfolio', () => {
  const holding = {
    symbol: 'ACME',
    name: 'Acme Tools, Inc.',
    kind: 'stock',
    sector: 'industrials',
    quantity: '1.5',
    average_cost: '30',
    market_price: '20',
    market_value: '30',
    unrealized_gain: '-15',
    weight: '0.333',
    opened_at: null,
    review_reasons: ['It fell by more than 20%.'],
    stopped_trading: false,
  };
  const portfolio = {
    as_of: new Date().toISOString(),
    cash: '60.1',
    total_value: '90.1',
    unrealized_gain: '-15',
    holdings: [holding],
  };

  test('says a loss in words and when the figures were made', async () => {
    mockServices.mac.on('GET /v1/portfolio', { body: portfolio });
    await open('/portfolio');
    expect(await screen.findByLabelText('Total: US$90.10')).toBeOnTheScreen();
    expect(screen.getByLabelText('Since you bought it: Down US$15.00')).toBeOnTheScreen();
    expect(screen.getByLabelText('Part of the account: 33.3%')).toBeOnTheScreen();
    expect(screen.getByText('Worth another look')).toBeOnTheScreen();
    expect(screen.getByText(/fell by more than 20%/)).toBeOnTheScreen();
    expect(screen.getByText(/^As of /)).toBeOnTheScreen();
    expect(screen.queryByText('These figures are old')).toBeNull();
  });

  test('offers to close only what stopped trading', async () => {
    const stopped = { ...holding, symbol: 'DEAD', stopped_trading: true };
    mockServices.mac.on('GET /v1/portfolio', {
      body: { ...portfolio, holdings: [holding, stopped] },
    });
    await open('/portfolio');
    await userEvent.press(await screen.findByRole('button', { name: 'Close DEAD…' }));
    expect(await screen.findByLabelText('Paid for each share, in US dollars')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Close ACME…' })).toBeNull();
  });

  test('warns about old figures', async () => {
    const body = { ...portfolio, as_of: '2026-01-05T14:00:00Z', holdings: [] };
    mockServices.mac.on('GET /v1/portfolio', { body });
    await open('/portfolio');
    expect(await screen.findByText('These figures are old')).toBeOnTheScreen();
    expect(screen.getByText('No holdings')).toBeOnTheScreen();
  });

  test('no data yet is not shown as an empty account', async () => {
    const message = 'The Mac has no account data yet.';
    mockServices.mac.refuse('GET /v1/portfolio', 503, 'portfolio_unavailable', message);
    await open('/portfolio');
    expect(await screen.findByText(message)).toBeOnTheScreen();
    expect(screen.queryByText('No holdings')).toBeNull();
  });
});

describe('Team', () => {
  test('shows what each agent found, and does not oversell few results', async () => {
    mockServices.mac.on('GET /v1/team', {
      body: {
        track_records: [
          {
            name: 'Every idea',
            finished_ideas: 2,
            unscored_ideas: 1,
            average_return: '-0.031',
            index_return: '0.012',
          },
        ],
        agent_records: [],
        research: [research],
      },
    });
    await open('/team');
    expect(await screen.findByText('Every idea')).toBeOnTheScreen();
    expect(screen.getByLabelText('Average result: −3.1%')).toBeOnTheScreen();
    expect(screen.getByLabelText(/Finished without a price: 1/)).toBeOnTheScreen();
    expect(screen.getByText(/skill from luck/)).toBeOnTheScreen();
    expect(screen.getByText('Accounts analyst: 4 out of 5')).toBeOnTheScreen();
    expect(screen.getByText('Warning: One weak quarter')).toBeOnTheScreen();
  });

  test('compares the stocks each analyst liked with the ones it doubted', async () => {
    const none = {
      finished_ideas: 0,
      unscored_ideas: 0,
      average_return: null,
      index_return: null,
    };
    const liked = {
      finished_ideas: 3,
      unscored_ideas: 1,
      average_return: '0.05',
      index_return: '0.02',
    };
    mockServices.mac.on('GET /v1/team', {
      body: {
        track_records: [],
        agent_records: [
          { agent: 'fundamentals', liked, doubted: none },
          { agent: 'filings', liked: none, doubted: none },
        ],
        research: [],
      },
    });
    await open('/team');
    expect(await screen.findByText('Accounts analyst')).toBeOnTheScreen();
    expect(screen.getByText('Stocks it liked')).toBeOnTheScreen();
    expect(screen.getByLabelText('Average result: 5%')).toBeOnTheScreen();
    expect(screen.getByLabelText(/Finished without a price: 1/)).toBeOnTheScreen();
    expect(screen.getByText(/skill from luck/)).toBeOnTheScreen();
    expect(screen.queryByText('Stocks it doubted')).toBeNull();
    expect(screen.queryByText('Filings analyst')).toBeNull();
  });

  test('a new team has no results and no research', async () => {
    mockServices.mac.on('GET /v1/team', {
      body: { track_records: [], agent_records: [], research: [] },
    });
    await open('/team');
    expect(await screen.findByText(/No idea has finished yet/)).toBeOnTheScreen();
    expect(screen.getByText(/No opinion has finished yet/)).toBeOnTheScreen();
    expect(screen.getByText(/has not brought an idea yet/)).toBeOnTheScreen();
  });
});

describe('Activity', () => {
  const entry = (id: number, change: object) => ({
    id,
    kind: 'order_approved',
    occurred_at: '2026-01-05T14:00:00Z',
    order,
    details: [],
    ...change,
  });
  const counts = { body: { last_7_days: 1, last_365_days: 4 } };

  test('lists decisions and adds older pages', async () => {
    mockServices.mac
      .on('GET /v1/trade-counts', counts)
      .on('GET /v1/activity', {
        body: {
          items: [
            entry(9, {
              kind: 'preferences_changed',
              order: null,
              details: ['limits.max_position'],
            }),
          ],
          next_cursor: 9,
        },
      })
      .on('GET /v1/activity?cursor=9', { body: { items: [entry(8, {})], next_cursor: null } });
    await open('/activity');
    expect(await screen.findByText(/Most in one stock/)).toBeOnTheScreen();
    expect(screen.getByLabelText('Last 7 days: 1')).toBeOnTheScreen();
    await userEvent.press(screen.getByRole('button', { name: 'Show older' }));
    expect(await screen.findByText('You approved an order')).toBeOnTheScreen();
    expect(screen.getByText('Buy 10 shares of ACME at US$42.50 or less')).toBeOnTheScreen();
    expect(screen.getByText('Settings changed')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Show older' })).toBeNull();
  });

  test('keeps what is there when an older page fails', async () => {
    mockServices.mac.on('GET /v1/trade-counts', counts).on('GET /v1/activity', {
      body: {
        items: [entry(9, { kind: 'order_rejected', details: ['Too large.'] })],
        next_cursor: 9,
      },
    });
    await open('/activity');
    await userEvent.press(await screen.findByRole('button', { name: 'Show older' }));
    expect(await screen.findByText('Older entries did not load')).toBeOnTheScreen();
    expect(screen.getByText('• Too large.')).toBeOnTheScreen();
  });

  test('explains an empty history', async () => {
    mockServices.mac
      .on('GET /v1/trade-counts', counts)
      .on('GET /v1/activity', { body: { items: [], next_cursor: null } });
    await open('/activity');
    expect(await screen.findByText(/Nothing has happened yet/)).toBeOnTheScreen();
  });
});
