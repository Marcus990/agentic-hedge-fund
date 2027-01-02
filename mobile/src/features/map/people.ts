import type { SFSymbol } from 'expo-symbols';

import type { AgentRole } from '@/api';

interface Look {
  /** Short enough for a small box on the map. */
  short: string;
  symbol: SFSymbol;
  /** One sentence for the page about it. */
  about: string;
}

export const AGENT_LOOKS: Partial<Record<AgentRole, Look>> = {
  fundamentals: {
    short: 'Financials',
    symbol: 'chart.pie.fill',
    about: 'Reads profits, debts and cash, and compares them with the share price.',
  },
  filings: {
    short: 'Filings',
    symbol: 'doc.text.fill',
    about: 'Reads official reports, and watches what company insiders buy.',
  },
  catalyst: {
    short: 'Events',
    symbol: 'bolt.fill',
    about: 'Looks for news and dates that could move the share price.',
  },
  trend_scout: {
    short: 'Trends',
    symbol: 'flame.fill',
    about: 'Looks for products that people suddenly use more.',
  },
  creator_crowd: {
    short: 'Attention',
    symbol: 'megaphone.fill',
    about: 'Checks whether attention from creators online looks healthy.',
  },
  position_monitor: {
    short: 'Holdings',
    symbol: 'eye.fill',
    about:
      'Checks the news about everything you own. It knows the names, but never how much you have.',
  },
  skeptic: {
    short: 'Skeptic',
    symbol: 'exclamationmark.shield.fill',
    about: 'Argues against every company, so that no idea goes unchallenged.',
  },
  portfolio_manager: {
    short: 'Manager',
    symbol: 'crown.fill',
    about: 'Weighs every view and decides which ideas reach you, if any.',
  },
};

const SOURCE_LOOKS: Record<string, Look> = {
  finra: {
    short: 'Short sales',
    symbol: 'arrow.down.right',
    about: 'FINRA: how many shares are sold by people who expect a fall.',
  },
  massive: {
    short: 'Prices',
    symbol: 'chart.xyaxis.line',
    about: 'Massive: daily prices, volumes, splits and dividends of US stocks.',
  },
  valuation: {
    short: 'Ratios',
    symbol: 'percent',
    about: 'Price to earnings and similar ratios, worked out on your Mac.',
  },
  sec: {
    short: 'SEC',
    symbol: 'building.columns.fill',
    about: 'The US regulator: company reports, events and insider trades.',
  },
  alpha_vantage: {
    short: 'Earnings',
    symbol: 'calendar',
    about: 'Alpha Vantage: when companies report their results.',
  },
  news: {
    short: 'News',
    symbol: 'newspaper.fill',
    about: 'Massive: recent articles and press releases about each company.',
  },
  apple_charts: {
    short: 'App charts',
    symbol: 'square.stack.3d.up.fill',
    about: 'Apple: which apps are downloaded most.',
  },
  steam: {
    short: 'Steam',
    symbol: 'gamecontroller.fill',
    about: 'Steam: how many people play each game.',
  },
  wikipedia: {
    short: 'Wikipedia',
    symbol: 'book.fill',
    about: 'How often people look up products and companies.',
  },
  creator: {
    short: 'Creators',
    symbol: 'play.rectangle.fill',
    about: 'Stocks that creators talked about, as you entered them.',
  },
  moomoo: {
    short: 'moomoo',
    symbol: 'briefcase.fill',
    about:
      'What your accounts hold, and live prices. Only the holdings monitor learns what you own, and never how much.',
  },
};

/** A source that the app does not know yet still gets its place, under the Mac's name. */
export function sourceLook(name: string): Look {
  return SOURCE_LOOKS[name] ?? { short: name, symbol: 'tray.full.fill', about: '' };
}
