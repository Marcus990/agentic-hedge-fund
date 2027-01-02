import type { SFSymbol } from 'expo-symbols';

import type { AgentRole } from '@/api';

interface Origin {
  /** Who publishes the data. */
  publisher: string;
  /** Where anyone can look at it. Nothing for data that is private or made here. */
  url: string | null;
  cost: string;
}

interface Look {
  /** Short enough for a small box on the map. */
  short: string;
  symbol: SFSymbol;
  /** One sentence for the page about it. */
  about: string;
}

export const AGENT_LOOKS: Partial<Record<AgentRole, Look>> = {
  fundamentals: {
    short: 'Fundamentals',
    symbol: 'chart.pie.fill',
    about: 'Reads profits, debts and cash, and asks whether the share price is sensible.',
  },
  filings: {
    short: 'Ownership',
    symbol: 'person.2.fill',
    about: 'Follows the money of insiders, activists, big funds and members of Congress.',
  },
  catalyst: {
    short: 'News & Events',
    symbol: 'bolt.fill',
    about:
      'Reads the news, company announcements and results dates that could move the share price.',
  },
  regulatory: {
    short: 'Regulatory',
    symbol: 'building.columns.circle.fill',
    about: 'Reads official records: government contracts, drug trials and recalls.',
  },
  street: {
    short: 'Wall Street',
    symbol: 'star.bubble.fill',
    about:
      'Follows real analysts: their ratings, price targets, profit forecasts and how often they were right.',
  },
  technical: {
    short: 'Technicals',
    symbol: 'waveform.path.ecg',
    about: 'Reads price trends, chart indicators and what large orders do.',
  },
  trend_scout: {
    short: 'Alt Data',
    symbol: 'flame.fill',
    about: 'Alternative data: looks for products that people suddenly use more.',
  },
  creator_crowd: {
    short: 'Sentiment',
    symbol: 'megaphone.fill',
    about: 'Watches Reddit and online creators, and warns when a stock is hyped.',
  },
  position_monitor: {
    short: 'Monitoring',
    symbol: 'eye.fill',
    about:
      'Checks the news about everything you own. It knows the names, but never how much you have.',
  },
  skeptic: {
    short: 'Short Desk',
    symbol: 'exclamationmark.shield.fill',
    about:
      'Argues against every company, as a short seller would. It only argues, and never bets against a share.',
  },
  portfolio_manager: {
    short: 'Portfolio Manager',
    symbol: 'crown.fill',
    about: 'Weighs the report of every desk and decides which ideas reach you, if any.',
  },
};

interface SourceLook extends Look {
  origin: Origin | null;
}

const SOURCE_LOOKS: Record<string, SourceLook> = {
  finra: {
    short: 'Short Sales',
    symbol: 'arrow.down.right',
    about: 'FINRA: how many shares are sold by people who expect a fall.',
    origin: {
      publisher: 'FINRA, which oversees US brokers',
      url: 'https://www.finra.org/finra-data/browse-catalog/equity-short-interest',
      cost: 'Free',
    },
  },
  massive: {
    short: 'Prices',
    symbol: 'chart.xyaxis.line',
    about: 'Massive: daily prices, volumes, splits and dividends of US stocks.',
    origin: {
      publisher: 'Massive, a market data company',
      url: 'https://massive.com',
      cost: 'Free plan, 5 requests a minute',
    },
  },
  valuation: {
    short: 'Ratios',
    symbol: 'percent',
    about: 'Price to earnings and similar ratios, worked out on your Mac.',
    origin: { publisher: 'Your Mac, from SEC figures and Massive prices', url: null, cost: 'Free' },
  },
  sec: {
    short: 'SEC',
    symbol: 'building.columns.fill',
    about: 'The US regulator: company reports, events and insider trades.',
    origin: {
      publisher: 'The SEC, which oversees US markets',
      url: 'https://www.sec.gov/edgar/search/',
      cost: 'Free',
    },
  },
  alpha_vantage: {
    short: 'Earnings',
    symbol: 'calendar',
    about: 'Alpha Vantage: when companies report their results.',
    origin: {
      publisher: 'Alpha Vantage, a market data company',
      url: 'https://www.alphavantage.co',
      cost: 'Free plan',
    },
  },
  news: {
    short: 'News',
    symbol: 'newspaper.fill',
    about: 'Massive: recent articles and press releases about each company.',
    origin: {
      publisher: 'News sites and press releases, through Massive',
      url: 'https://massive.com',
      cost: 'Free plan',
    },
  },
  planned_sales: {
    short: 'Planned Sales',
    symbol: 'calendar.badge.minus',
    about: 'Notices from managers and large owners who are about to sell their shares.',
    origin: {
      publisher: 'The SEC, which oversees US markets (Form 144)',
      url: 'https://www.sec.gov/edgar/search/#/forms=144',
      cost: 'Free',
    },
  },
  congress: {
    short: 'Congress',
    symbol: 'person.3.fill',
    about:
      'Shares that members of the US House and Senate and their families bought or sold. They may report up to 45 days late.',
    origin: {
      publisher:
        'The House from its Clerk. The Senate from a public copy of its records, because its own site does not admit apps',
      url: 'https://disclosures-clerk.house.gov/FinancialDisclosure',
      cost: 'Free',
    },
  },
  big_funds: {
    short: 'Big Funds',
    symbol: 'building.2.fill',
    about:
      'How many of more than 8,000 large investors hold a share, compared with three months earlier. They report only four times a year.',
    origin: {
      publisher: 'The SEC, which oversees US markets (Form 13F)',
      url: 'https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets',
      cost: 'Free',
    },
  },
  jobs: {
    short: 'Jobs',
    symbol: 'briefcase.fill',
    about: 'How many jobs a company has open. Only some companies use a board that we can read.',
    origin: {
      publisher: 'The companies, on their Greenhouse and Lever job boards',
      url: 'https://www.greenhouse.com',
      cost: 'Free',
    },
  },
  economy: {
    short: 'Economy',
    symbol: 'percent',
    about: 'Interest rates and inflation in the US and Canada, and US unemployment.',
    origin: {
      publisher: 'The US Treasury, the US Bureau of Labor Statistics and the Bank of Canada',
      url: 'https://www.bankofcanada.ca/rates/',
      cost: 'Free',
    },
  },
  contracts: {
    short: 'Contracts',
    symbol: 'building.columns.fill',
    about: 'Large contracts that the US government signed with the company in the last six months.',
    origin: {
      publisher: 'USAspending, by the US Treasury',
      url: 'https://www.usaspending.gov',
      cost: 'Free',
    },
  },
  trials: {
    short: 'Drug Trials',
    symbol: 'cross.case.fill',
    about: 'Medical studies that the company runs, and whether one was stopped.',
    origin: {
      publisher: 'The US National Library of Medicine',
      url: 'https://clinicaltrials.gov',
      cost: 'Free',
    },
  },
  recalls: {
    short: 'Recalls',
    symbol: 'exclamationmark.triangle.fill',
    about: 'Food, medicine, devices and cars that the company had to call back.',
    origin: {
      publisher: 'The US food and drug agency (FDA) and road safety agency (NHTSA)',
      url: 'https://www.recalls.gov',
      cost: 'Free',
    },
  },
  apple_charts: {
    short: 'App Charts',
    symbol: 'square.stack.3d.up.fill',
    about: 'Apple: which apps are downloaded most.',
    origin: { publisher: 'Apple', url: 'https://rss.marketingtools.apple.com', cost: 'Free' },
  },
  steam: {
    short: 'Steam',
    symbol: 'gamecontroller.fill',
    about: 'Steam: how many people play each game.',
    origin: {
      publisher: 'Valve, which runs Steam',
      url: 'https://store.steampowered.com/charts/',
      cost: 'Free',
    },
  },
  wikipedia: {
    short: 'Wikipedia',
    symbol: 'book.fill',
    about: 'How often people look up products and companies.',
    origin: {
      publisher: 'The Wikimedia Foundation',
      url: 'https://pageviews.wmcloud.org',
      cost: 'Free',
    },
  },
  analysts: {
    short: 'Ratings',
    symbol: 'star.fill',
    about:
      'Ratings, price targets and profit forecasts of Wall Street analysts, with their track records.',
    origin: {
      publisher: 'TipRanks and Morningstar, through moomoo',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
  signals: {
    short: 'Signals',
    symbol: 'waveform',
    about:
      'Fifteen chart indicators, such as RSI, MACD and Bollinger bands, and the flow of large orders.',
    origin: {
      publisher: 'moomoo, your broker',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
  reddit: {
    short: 'Reddit',
    symbol: 'bubble.left.and.bubble.right.fill',
    about: 'How often each stock is mentioned in stock forums on Reddit. Only counts, no posts.',
    origin: {
      publisher: 'ApeWisdom, which counts mentions on Reddit',
      url: 'https://apewisdom.io',
      cost: 'Free',
    },
  },
  creator: {
    short: 'Creators',
    symbol: 'play.rectangle.fill',
    about: 'Stocks that creators talked about, as you entered them.',
    origin: { publisher: 'You', url: null, cost: 'Free' },
  },
  moomoo: {
    short: 'moomoo',
    symbol: 'briefcase.fill',
    about:
      'What your accounts hold, and live prices. Only the monitoring desk learns what you own, and never how much.',
    origin: {
      publisher: 'moomoo, your broker',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
};

/** A source that the app does not know yet still gets its place, under the Mac's name. */
export function sourceLook(name: string): SourceLook {
  return SOURCE_LOOKS[name] ?? { short: name, symbol: 'tray.full.fill', about: '', origin: null };
}
