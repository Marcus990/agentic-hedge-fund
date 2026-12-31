import type { AgentRole } from '@/api';

export const AGENTS: Record<AgentRole, string> = {
  fundamentals: 'Accounts analyst',
  filings: 'Filings analyst',
  catalyst: 'Events analyst',
  trend_scout: 'Trend scout',
  creator_crowd: 'Online attention scout',
  skeptic: 'Skeptic',
  portfolio_manager: 'Portfolio manager',
  position_monitor: 'Holdings monitor',
  performance_reviewer: 'Results reviewer',
};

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
