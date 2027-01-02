import type { AgentRole } from '@/api';

/** Named after the desks of a real fund. `docs/ARCHITECTURE.md` lists what each covers. */
export const AGENTS: Record<AgentRole, string> = {
  fundamentals: 'Fundamental Research',
  filings: 'Ownership Desk',
  catalyst: 'News & Events Desk',
  regulatory: 'Policy & Regulatory Desk',
  street: 'Wall Street Desk',
  technical: 'Technical Analysis Desk',
  trend_scout: 'Alternative Data Desk',
  creator_crowd: 'Sentiment Desk',
  skeptic: 'Short Desk',
  portfolio_manager: 'Portfolio Manager',
  position_monitor: 'Portfolio Monitoring',
  performance_reviewer: 'Performance Desk',
};

const SOURCES: Record<string, string> = {
  sec: 'Filing with the US regulator (SEC)',
  massive: 'Market data (Massive)',
  finra: 'Short sales (FINRA)',
  alpha_vantage: 'Earnings calendar (Alpha Vantage)',
  wikipedia: 'Wikipedia page views',
  steam: 'Steam',
  apple_charts: 'Apple charts',
  news: 'News article',
  planned_sales: 'Notice of a planned insider sale (SEC)',
  congress: 'Trades of members of Congress',
  big_funds: 'Number of big investors (SEC)',
  contracts: 'US government contract',
  trials: 'Medical study',
  recalls: 'Product recall',
  jobs: 'Open jobs',
  economy: 'Interest rates, inflation and jobs',
  analysts: 'Wall Street ratings (TipRanks and Morningstar)',
  signals: 'Technical signals (moomoo)',
  flows: 'Order flow (moomoo)',
  reddit: 'Mentions on Reddit (ApeWisdom)',
  creator: 'Post by a creator',
  valuation: 'Price ratios (moomoo and SEC)',
  moomoo: 'Your accounts (moomoo)',
};

/** Shows the Mac's own name when the app does not know the source yet. */
export function sourceLabel(name: string): string {
  return SOURCES[name] ?? name;
}

/** Every setting that a person can change, by the name the Mac uses for it. */
export const SETTINGS: Record<string, string> = {
  horizon_years: 'Years until you need the money',
  excluded_symbols: 'Stocks to leave out',
  excluded_sectors: 'Industries to leave out',
  'limits.max_pick_sleeve': 'Most of the account in picks',
  'limits.max_position': 'Most in one stock',
  'limits.max_sector': 'Most in one industry',
  'limits.min_order_value': 'Smallest order',
  'limits.warn_trades_per_week': 'Trades a week before a warning',
  'limits.max_trades_per_week': 'Most trades a week',
  'limits.max_trades_per_year': 'Most trades a year',
  'limits.warn_sell_within_days': 'Days in which a sale counts as early',
};

/** Shows the Mac's own name when the app does not know it yet, instead of hiding it. */
export function settingLabel(name: string): string {
  return SETTINGS[name] ?? name;
}
