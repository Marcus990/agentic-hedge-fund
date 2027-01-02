import { PRACTICE } from '@/accounts';
import type {
  HoldingView,
  OrderView,
  PitchView,
  PortfolioView,
  PreferencesContentOutput,
  RunReport,
  RunSummary,
  TeamActivity,
  TicketView,
} from '@/api';
import { contentDigest } from '@/signing/digest';

const TICKET_ID = '6f1c2b1e-8f0a-4c8e-9b57-0d5c1f2a3b4c';
const PITCH_ID = '33333333-3333-4333-8333-333333333333';
export const NONCE = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8';

/** Open until the market closes, which is several hours after it was made. */
export const order: OrderView = {
  id: TICKET_ID,
  account_id: PRACTICE.id,
  pitch_id: PITCH_ID,
  mode: 'paper',
  symbol: 'ACME',
  side: 'buy',
  quantity: 10,
  limit_price: '42.5',
  created_at: '2026-01-05T14:00:00Z',
  expires_at: '2026-01-05T21:00:00Z',
};

export function ticket(change: Partial<TicketView> = {}): TicketView {
  return {
    order,
    notional: '425',
    state: 'awaiting_decision',
    reasons: [],
    progress: null,
    ...change,
  };
}

export function orderChallenge(content: OrderView = order, notional = '425') {
  return {
    purpose: 'order-approval',
    nonce: NONCE,
    subject: content.id,
    digest: contentDigest(content),
    decision: 'approve',
    expires_at: '2026-01-05T14:02:00Z',
    order: content,
    notional,
  };
}

export const research: PitchView = {
  pitch: {
    id: PITCH_ID,
    symbol: 'ACME',
    company_name: 'Acme Tools',
    created_at: '2026-01-05T13:55:00Z',
    business: 'Makes anvils',
    variant_view: 'Demand is higher than people think',
    evidence: [
      {
        kind: 'fundamentals',
        direction: 'supports',
        statement: 'Margins rose',
        fact_ids: ['f1'],
        numbers: [],
      },
    ],
    catalysts: [{ description: 'Next report', expected_on: '2026-02-10' }],
    valuation: { bear: '30', base: '50', bull: '60', method: 'Based on profit.' },
    bear_case: 'Customers may leave',
    response_to_skeptic: 'Contracts run two years',
    kill_criteria: ['Margins fall below 10%'],
    review_on: '2026-07-01',
    suggested_weight: '0.045',
    unknowns: ['Who the largest customer is'],
  },
  scorecards: [
    {
      id: '44444444-4444-4444-8444-444444444444',
      agent: 'fundamentals',
      symbol: 'ACME',
      created_at: '2026-01-05T13:50:00Z',
      score: 4,
      confidence: '0.7',
      summary: 'Solid accounts',
      evidence: [],
      warnings: ['One weak quarter'],
      unknowns: [],
    },
  ],
  skeptic_memo: {
    id: '55555555-5555-4555-8555-555555555555',
    symbol: 'ACME',
    created_at: '2026-01-05T13:52:00Z',
    headline: null,
    strongest_case: 'Growth is slowing down',
    evidence: [
      {
        kind: 'market_event',
        direction: 'opposes',
        statement: 'A rival cut its prices',
        fact_ids: ['f2'],
        numbers: [],
      },
    ],
    missing_evidence: [],
    kill_criteria: ['Sales fall'],
  },
  sources: [
    {
      fact_id: 'f1',
      source: 'sec',
      url: 'https://www.sec.gov/filing',
      published_at: '2025-11-03T21:00:00Z',
    },
    { fact_id: 'f2', source: 'new_source', url: null, published_at: '2025-12-01T21:00:00Z' },
  ],
  blocked_because: [],
};

export const run: RunReport = {
  started_at: '2026-01-05T13:00:00Z',
  finished_at: '2026-01-05T13:55:00Z',
  outcome: 'finished',
  stopped_at: null,
  stopped_because: null,
  companies: [
    {
      symbol: 'ACME',
      company_name: 'Acme Tools, Inc.',
      scorecards: research.scorecards,
      skeptic_memo: research.skeptic_memo,
      gaps: [],
      yearly_profits: [
        { year_ends_on: '2023-12-31', amount: 120_000_000 },
        { year_ends_on: '2024-12-31', amount: -45_000_000 },
        { year_ends_on: '2025-12-31', amount: 310_000_000 },
      ],
    },
  ],
};

export const team: TeamActivity = {
  outcome: 'finished',
  started_at: run.started_at,
  finished_at: run.finished_at,
  current_step: null,
  sources: [
    {
      source: 'sec',
      state: 'done',
      steps: [
        {
          name: 'filings',
          detail: '12 new, 12 read, 0 unreadable',
          failed: false,
          finished_at: '2026-01-05T13:10:00Z',
        },
      ],
    },
    { source: 'finra', state: 'failed', steps: [] },
    { source: 'moomoo', state: 'done', steps: [] },
  ],
  agents: [
    {
      agent: 'fundamentals',
      state: 'done',
      symbol: null,
      accepted: 1,
      rejected: 0,
      reads: [{ source: 'sec', facts: 35 }],
      hears: [],
    },
    {
      agent: 'skeptic',
      state: 'done',
      symbol: null,
      accepted: 1,
      rejected: 0,
      reads: [
        { source: 'sec', facts: 35 },
        { source: 'finra', facts: 0 },
      ],
      hears: ['fundamentals'],
    },
    {
      agent: 'portfolio_manager',
      state: 'done',
      symbol: null,
      accepted: 0,
      rejected: 0,
      reads: [],
      hears: ['fundamentals', 'skeptic'],
    },
  ],
};

export const runSummary: RunSummary = {
  started_at: run.started_at,
  outcome: 'finished',
  companies: 1,
  undecided: 0,
};

export const holding: HoldingView = {
  symbol: 'ACME',
  name: 'Acme Tools, Inc.',
  kind: 'stock',
  sector: 'industrials',
  quantity: '12',
  sellable_shares: 12,
  average_cost: '30',
  market_price: '43',
  market_value: '516',
  unrealized_gain: '156',
  weight: '0.05',
  opened_at: '2026-01-02T15:00:00Z',
  review_reasons: [],
  stopped_trading: false,
  checkup: null,
};

export const portfolio: PortfolioView = {
  as_of: '2026-01-05T14:00:00Z',
  cash: '100',
  total_value: '616',
  unrealized_gain: '156',
  holdings: [holding],
  other_holdings: [],
  can_sell: true,
};

export const today = {
  ideas: [{ pitch: research.pitch, ticket: ticket(), blocked_because: [] }],
  kill_switch_is_on: false,
  latest_run: runSummary,
};

export const preferences: PreferencesContentOutput = {
  horizon_years: 10,
  excluded_symbols: ['ACME'],
  excluded_sectors: [],
  limits: {
    max_pick_sleeve: '0.1',
    max_position: '0.05',
    max_sector: '0.1',
    min_order_value: '400',
    warn_trades_per_week: 3,
    max_trades_per_week: 5,
    max_trades_per_year: 24,
    warn_sell_within_days: 90,
  },
};
