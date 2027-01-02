import { screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { fakeServices } from '@/testing/fake-services';
import { holding, order, portfolio, research, today } from '@/testing/fixtures';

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

describe('the account', () => {
  const losing = {
    ...holding,
    quantity: '1.5',
    market_value: '30',
    unrealized_gain: '-15',
    weight: '0.333',
    review_reasons: ['It fell by more than 20%.'],
  };
  const account = {
    ...portfolio,
    as_of: new Date().toISOString(),
    total_value: '90.1',
    unrealized_gain: '-15',
    holdings: [losing],
  };

  beforeEach(() => {
    mockServices.mac.on('GET /v1/today', { body: { ...today, ideas: [] } });
  });

  test('says a loss in words, and opens the details of a holding', async () => {
    mockServices.mac.on('GET /v1/portfolio', { body: account });
    await open('/');
    expect(await screen.findByText('US$90.10')).toBeOnTheScreen();
    expect(screen.getAllByText('Down US$15.00')).toHaveLength(2);
    expect(screen.queryByText('These figures are old')).toBeNull();
    await userEvent.press(screen.getByRole('button', { name: /Acme Tools.*Worth another look/ }));
    expect(await screen.findByText(/fell by more than 20%/)).toBeOnTheScreen();
    expect(screen.getByLabelText('Since you bought it: Down US$15.00')).toBeOnTheScreen();
    expect(screen.getByLabelText('Part of the account: 33.3%')).toBeOnTheScreen();
  });

  test.each([
    [true, 'Close ACME…', 'Sell ACME…'],
    [false, 'Sell ACME…', 'Close ACME…'],
  ])('when trading stopped is %s, it offers "%s"', async (hasStopped, offered, missing) => {
    const holdings = [{ ...losing, stopped_trading: hasStopped }];
    mockServices.mac.on('GET /v1/portfolio', { body: { ...account, holdings } });
    await open('/holding/ACME');
    expect(await screen.findByRole('button', { name: offered })).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: missing })).toBeNull();
  });

  test('news about a holding is on Home, and its sources are one tap away', async () => {
    const checkup = {
      status: 'watch',
      headline: 'A large customer may leave',
      summary: 'Its contract ends soon.',
      evidence: [
        {
          kind: 'market_event',
          direction: 'opposes',
          statement: 'The customer talks to a rival',
          fact_ids: ['n'],
          numbers: [],
        },
      ],
      sources: [
        {
          fact_id: 'n',
          source: 'news',
          url: 'https://example.com/a',
          published_at: '2026-01-04T12:00:00Z',
        },
      ],
      watch_for: ['The contract is not renewed'],
      created_at: '2026-01-05T12:00:00Z',
    };
    const holdings = [{ ...losing, review_reasons: [], checkup }];
    mockServices.mac.on('GET /v1/portfolio', { body: { ...account, holdings } });
    await open('/');
    await userEvent.press(
      await screen.findByRole('button', { name: /Acme Tools.*A large customer may leave/ }),
    );
    expect(await screen.findByText('Something to watch')).toBeOnTheScreen();
    await userEvent.press(screen.getByRole('button', { name: /What this is based on/ }));
    expect(screen.getByRole('link', { name: /News article/ })).toBeOnTheScreen();
  });

  test('a stock that is no longer held says so', async () => {
    mockServices.mac.on('GET /v1/portfolio', { body: account });
    await open('/holding/GONE');
    expect(await screen.findByText('You do not hold GONE.')).toBeOnTheScreen();
  });

  test('warns about old figures', async () => {
    const body = { ...account, as_of: '2026-01-05T14:00:00Z', holdings: [] };
    mockServices.mac.on('GET /v1/portfolio', { body });
    await open('/');
    expect(await screen.findByText('These figures are old')).toBeOnTheScreen();
    expect(screen.getByText(/It is all in cash/)).toBeOnTheScreen();
  });

  test('ideas still show when there are no figures yet', async () => {
    mockServices.mac
      .on('GET /v1/today', { body: today })
      .refuse('GET /v1/portfolio', 503, 'portfolio_unavailable');
    await open('/');
    expect(await screen.findByText('No account figures yet')).toBeOnTheScreen();
    expect(screen.getByText('Acme Tools')).toBeOnTheScreen();
    expect(screen.queryByText(/It is all in cash/)).toBeNull();
  });
});

describe('Track record', () => {
  test('does not oversell few results, and lists past ideas', async () => {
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
    await open('/results');
    expect(await screen.findByText('Every idea')).toBeOnTheScreen();
    expect(screen.getByLabelText('Average result: −3.1%')).toBeOnTheScreen();
    expect(screen.getByLabelText(/Finished without a price: 1/)).toBeOnTheScreen();
    expect(screen.getByText(/skill from luck/)).toBeOnTheScreen();
    await userEvent.press(screen.getByRole('button', { name: /Acme Tools/ }));
    expect(mockServices.mac.count(`GET /v1/pitches/${research.pitch.id}`)).toBe(1);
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
    await open('/results');
    expect(await screen.findByText('Fundamental research')).toBeOnTheScreen();
    expect(screen.getByText('Stocks it liked')).toBeOnTheScreen();
    expect(screen.getByLabelText('Average result: 5%')).toBeOnTheScreen();
    expect(screen.getByLabelText(/Finished without a price: 1/)).toBeOnTheScreen();
    expect(screen.getByText(/skill from luck/)).toBeOnTheScreen();
    expect(screen.queryByText('Stocks it doubted')).toBeNull();
    expect(screen.queryByText('Ownership desk')).toBeNull();
  });

  test('a new team has no results and no research', async () => {
    mockServices.mac.on('GET /v1/team', {
      body: { track_records: [], agent_records: [], research: [] },
    });
    await open('/results');
    expect(await screen.findByText(/No idea has finished yet/)).toBeOnTheScreen();
    expect(screen.getByText(/No opinion has finished yet/)).toBeOnTheScreen();
    expect(screen.queryByText('Past ideas')).toBeNull();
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
    expect(screen.getByLabelText('Trades in 7 days: 1')).toBeOnTheScreen();
    await userEvent.press(screen.getByRole('button', { name: 'Show older' }));
    expect(await screen.findByText('You approved an order')).toBeOnTheScreen();
    expect(screen.getByLabelText(/Buy 10 shares, US\$42.50 or less/)).toBeOnTheScreen();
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
    expect(screen.getByText('Too large.')).toBeOnTheScreen();
  });

  test('explains an empty history', async () => {
    mockServices.mac
      .on('GET /v1/trade-counts', counts)
      .on('GET /v1/activity', { body: { items: [], next_cursor: null } });
    await open('/activity');
    expect(await screen.findByText(/Nothing yet/)).toBeOnTheScreen();
  });
});
