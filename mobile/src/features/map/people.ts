import type { SFSymbol } from 'expo-symbols';

import type { AgentRole } from '@/api';
import { AGENTS } from '@/features/labels';

interface Origin {
  /** Who publishes the data. */
  publisher: string;
  /** Where anyone can look at it. Nothing for data that is private or made here. */
  url: string | null;
  cost: string;
}

export interface Look {
  /** Short enough for a small box on the map. */
  short: string;
  symbol: SFSymbol;
  /** What it does, in one sentence. */
  about: string;
  /** Why the team has it, in one or two short sentences. */
  why: string;
}

const AGENT_LOOKS: Record<AgentRole, Look> = {
  fundamentals: {
    short: 'Fundamentals',
    symbol: 'chart.pie.fill',
    about: 'Reads profits, debts, cash and price ratios to judge how good the business is.',
    why: 'A share is a piece of a business, so this counts the most.',
  },
  filings: {
    short: 'Ownership',
    symbol: 'person.2.fill',
    about:
      'Follows insiders, large owners, big funds and members of Congress as they buy and sell.',
    why: 'People who know a company well often act before others notice.',
  },
  catalyst: {
    short: 'News & Events',
    symbol: 'bolt.fill',
    about: 'Reads the news, company announcements and results dates.',
    why: 'One event can change what a company is worth overnight.',
  },
  regulatory: {
    short: 'Regulatory',
    symbol: 'building.columns.circle.fill',
    about: 'Reads official records: government contracts, drug trials and recalls.',
    why: 'These show up in public records before they show up in profits.',
  },
  street: {
    short: 'Wall Street',
    symbol: 'star.bubble.fill',
    about:
      'Follows real analysts: their ratings, price targets, forecasts and how often they were right.',
    why: 'They talk to companies all day. A change of mind says more than the rating itself.',
  },
  technical: {
    short: 'Technicals',
    symbol: 'waveform.path.ecg',
    about: 'Reads price trends, chart signals, and what large, short and option traders do.',
    why: 'It helps with timing. It can never justify a purchase by itself.',
  },
  trend_scout: {
    short: 'Alt Data',
    symbol: 'flame.fill',
    about: 'Watches how many people use, play or look up a company’s products.',
    why: 'Demand can grow months before a company reports it.',
  },
  creator_crowd: {
    short: 'Sentiment',
    symbol: 'megaphone.fill',
    about: 'Watches how much a stock is talked about on Reddit and by creators.',
    why: 'It warns when a price may rest on hype.',
  },
  position_monitor: {
    short: 'Monitoring',
    symbol: 'eye.fill',
    about: 'Checks the news about everything you own, every day.',
    why: 'You hear about trouble early. It knows the names, but never how much you have.',
  },
  skeptic: {
    short: 'Short Desk',
    symbol: 'exclamationmark.shield.fill',
    about: 'Argues against every company, as a short seller would.',
    why: 'Every idea must survive its strongest critic. It never bets against a share.',
  },
  portfolio_manager: {
    short: 'Portfolio Manager',
    symbol: 'crown.fill',
    about: 'Weighs the reports of all desks and decides which ideas reach you, if any.',
    why: 'One place has to compare everything. Most days the answer is no.',
  },
  performance_reviewer: {
    short: 'Performance',
    symbol: 'chart.line.uptrend.xyaxis',
    about: 'Looks back at how past ideas turned out.',
    why: 'The team can only get better if somebody keeps score.',
  },
};

/** An agent that the app does not know yet still gets its place, under the Mac's name. */
export function agentLook(role: AgentRole): Look {
  const isKnown = Object.hasOwn(AGENT_LOOKS, role);
  return isKnown
    ? AGENT_LOOKS[role]
    : { short: AGENTS[role] ?? role, symbol: 'person.fill', about: '', why: '' };
}

interface SourceLook extends Look {
  origin: Origin | null;
}

const SOURCE_LOOKS: Record<string, SourceLook> = {
  finra: {
    short: 'Short Sales',
    symbol: 'arrow.down.right',
    about: 'How many shares traders have borrowed and sold because they expect a fall.',
    why: 'Heavy betting against a company is a warning worth checking.',
    origin: {
      publisher: 'FINRA, which oversees US brokers',
      url: 'https://www.finra.org/finra-data/browse-catalog/equity-short-interest',
      cost: 'Free',
    },
  },
  massive: {
    short: 'Prices',
    symbol: 'chart.xyaxis.line',
    about: 'Daily prices, trading volumes, splits and dividends of US stocks.',
    why: 'Every trend and every order starts from the right price.',
    origin: {
      publisher: 'Massive, a market data company',
      url: 'https://massive.com',
      cost: 'Free plan, 5 requests a minute',
    },
  },
  valuation: {
    short: 'Ratios',
    symbol: 'percent',
    about:
      'Price compared with profit, sales and assets, next to the company’s own past and its industry.',
    why: 'A great company can still be too expensive.',
    origin: {
      publisher: 'moomoo, your broker. Three more are worked out on your Mac from SEC reports',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
  sec: {
    short: 'SEC',
    symbol: 'building.columns.fill',
    about: 'Company reports, announcements and insider trades, filed with the US regulator.',
    why: 'Companies must tell the truth here by law, so it is the most reliable source.',
    origin: {
      publisher: 'The SEC, which oversees US markets',
      url: 'https://www.sec.gov/edgar/search/',
      cost: 'Free',
    },
  },
  alpha_vantage: {
    short: 'Earnings',
    symbol: 'calendar',
    about: 'The days on which companies report their results.',
    why: 'Prices move most around results, and a changed date can be a sign.',
    origin: {
      publisher: 'Alpha Vantage, a market data company',
      url: 'https://www.alphavantage.co',
      cost: 'Free plan',
    },
  },
  news: {
    short: 'News',
    symbol: 'newspaper.fill',
    about: 'Recent articles and press releases about each company.',
    why: 'It catches events that numbers show only months later.',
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
    why: 'You see the sale coming before it happens.',
    origin: {
      publisher: 'The SEC, which oversees US markets (Form 144)',
      url: 'https://www.sec.gov/edgar/search/#/forms=144',
      cost: 'Free',
    },
  },
  congress: {
    short: 'Congress',
    symbol: 'person.3.fill',
    about: 'Shares that members of the US House and Senate and their families traded.',
    why: 'Some hear about new rules early. They may report up to 45 days late.',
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
    about: 'How many of more than 8,000 large investors hold a share, and how that changed.',
    why: 'It shows whether professionals are coming or leaving. They report four times a year.',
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
    why: 'Companies that expect to grow hire first.',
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
    why: 'They affect what every share is worth.',
    origin: {
      publisher: 'The US Treasury, the US Bureau of Labor Statistics and the Bank of Canada',
      url: 'https://www.bankofcanada.ca/rates/',
      cost: 'Free',
    },
  },
  contracts: {
    short: 'Contracts',
    symbol: 'building.columns.fill',
    about: 'Large contracts that the US government signed with a company in the last six months.',
    why: 'A big contract means income for years.',
    origin: {
      publisher: 'USAspending, by the US Treasury',
      url: 'https://www.usaspending.gov',
      cost: 'Free',
    },
  },
  trials: {
    short: 'Drug Trials',
    symbol: 'cross.case.fill',
    about: 'Medical studies that a company runs, and whether one was stopped.',
    why: 'One study can make or break a drug company.',
    origin: {
      publisher: 'The US National Library of Medicine',
      url: 'https://clinicaltrials.gov',
      cost: 'Free',
    },
  },
  recalls: {
    short: 'Recalls',
    symbol: 'exclamationmark.triangle.fill',
    about: 'Food, medicine, devices and cars that a company had to call back.',
    why: 'Recalls cost money and trust.',
    origin: {
      publisher: 'The US food and drug agency (FDA) and road safety agency (NHTSA)',
      url: 'https://www.recalls.gov',
      cost: 'Free',
    },
  },
  apple_charts: {
    short: 'App Charts',
    symbol: 'square.stack.3d.up.fill',
    about: 'Which apps are downloaded most.',
    why: 'A rising app can mean rising sales.',
    origin: { publisher: 'Apple', url: 'https://rss.marketingtools.apple.com', cost: 'Free' },
  },
  steam: {
    short: 'Steam',
    symbol: 'gamecontroller.fill',
    about: 'How many people play each game.',
    why: 'Players come before a game maker’s profits.',
    origin: {
      publisher: 'Valve, which runs Steam',
      url: 'https://store.steampowered.com/charts/',
      cost: 'Free',
    },
  },
  wikipedia: {
    short: 'Wikipedia',
    symbol: 'book.fill',
    about: 'How often people look up a company’s products.',
    why: 'Curiosity often comes before buying.',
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
    why: 'It shows what professionals expect, and who of them is usually right.',
    origin: {
      publisher: 'TipRanks and Morningstar, through moomoo',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
  signals: {
    short: 'Signals',
    symbol: 'waveform',
    about: 'Fifteen chart indicators, such as RSI and MACD, plus chart patterns and crossovers.',
    why: 'It shows whether a price rose or fell unusually fast.',
    origin: {
      publisher: 'moomoo, your broker',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
  flows: {
    short: 'Order Flow',
    symbol: 'arrow.left.arrow.right',
    about:
      'What large orders, short sellers and option traders do, and what owners paid on average.',
    why: 'It shows who is buying and selling behind the price.',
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
    why: 'A sudden jump often means hype.',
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
    why: 'It keeps score of who is worth listening to.',
    origin: { publisher: 'You', url: null, cost: 'Free' },
  },
  moomoo: {
    short: 'moomoo',
    symbol: 'briefcase.fill',
    about: 'What your accounts hold, and live prices.',
    why: 'The team must know what you own. Agents see the names, but never how much.',
    origin: {
      publisher: 'moomoo, your broker',
      url: 'https://www.moomoo.com/ca',
      cost: 'Free with your account',
    },
  },
};

/** A source that the app does not know yet still gets its place, under the Mac's name. */
export function sourceLook(name: string): SourceLook {
  return (
    SOURCE_LOOKS[name] ?? {
      short: name,
      symbol: 'tray.full.fill',
      about: '',
      why: '',
      origin: null,
    }
  );
}

/** The last two boxes of the map, which are neither a source nor an agent. */
export const END_LOOKS: Record<'rules' | 'you', Look & { name: string }> = {
  rules: {
    short: 'Risk',
    name: 'Risk Management',
    symbol: 'checkmark.shield.fill',
    about: 'Checks every order against your limits and sets its size.',
    why: 'These are fixed rules, not an AI, so nobody can talk them into more.',
  },
  you: {
    short: 'You Decide',
    name: 'You',
    symbol: 'faceid',
    about: 'You read each idea and approve or skip it with Face ID.',
    why: 'It is your money. Nothing is bought or sold without you.',
  },
};
