# How much each agent and source counts

The owner sets a level for each analyst and source: off, low, normal or high. Code turns
the levels into weights of 0, 1, 2 and 3.

- **An analyst's share** is its own level times the average level of the sources it cites,
  divided by the total of all analysts.
- **The team's score** is the average of the analysts' scores by those shares. A company
  below 3 out of 5 never reaches the portfolio manager.
- **Off** means that an analyst is not asked, or that no analyst sees that source.

The levels cannot loosen anything. The skeptic and the holdings monitor always see every
source. Each idea still needs evidence from a company filing, the risk limits and the
owner's Face ID. Company filings cannot be turned off, and either the financials or the
filings analyst must stay on.

## Why the defaults are what they are

They are a reading of the studies below, not a formula. Returns found in studies are
usually smaller afterwards: across 97 published signals they fell by
[about 58% after publication](https://econpapers.repec.org/RePEc:bla:jfinan:v:71:y:2016:i:1:p:5-32).
So the levels are coarse on purpose.

| Signal | Default | What was found |
| --- | --- | --- |
| Company accounts | High | [Profitable firms earned more than unprofitable ones](https://www.nber.org/papers/w15940) |
| Insider trades | High | [Unusual insider trades earned 0.82% a month extra, routine ones nothing](https://www.nber.org/papers/w16454) |
| Company reports | High | [Changes in yearly reports led returns for up to 18 months](https://www.nber.org/papers/w25084) |
| Price ratios | Normal | [Cheap shares did better when the firm was also profitable](https://www.nber.org/papers/w15940) |
| Price trends | Normal | [Winners kept winning for 3 to 12 months](https://econpapers.repec.org/RePEc:bla:jfinan:v:48:y:1993:i:1:p:65-91), then gave part of it back |
| Earnings dates | Normal | [Firms that moved results earlier beat those that moved them later by about 2.6% in the next month](https://wallstreethorizon.com/news/So) |
| News | Low | [Weekly news predicted returns for one quarter](https://www.federalreserve.gov/econres/feds/news-versus-sentiment-predicting-stock-returns-from-news-stories.htm), which is short for a patient owner |
| Planned insider sales | Low | [Insiders' purchases told more than their sales](https://www.nber.org/papers/w6656) |
| Congress trades | Low | [From 2012 to 2023, members matched the market at best](https://www.nber.org/papers/w35041) |
| Big investors | Low | [Shares that lost the most fund holders did about 5% worse in the next year](https://www.nber.org/papers/w8151), but our reports are up to five months old |
| Government contracts | Low | [Winners of large contracts beat the market](https://ideas.repec.org/a/eee/ecolet/v252y2025ics0165176525001727.html), mostly large companies, in one study |
| Drug trials | Normal | [Shares moved 0.8% on good results and fell 2% on bad ones, which lasted longer](https://pmc.ncbi.nlm.nih.gov/articles/PMC3737210/), from 24 medicines of large companies |
| Product recalls | Low | [Shares fell at 296 recalls, more for dangerous products](https://epublications.marquette.edu/mgmt_fac/332), measured around the announcement |
| Rates and inflation | Low | [Most ways to predict the market from them failed](https://www.nber.org/papers/w10483), so they are context only |
| Searches and page views | Low | [Prices rose for two weeks, then fell back](https://rady.ucsd.edu/faculty/directory/engelberg/pub/portfolios/GOOGLE.pdf), measured with Google searches |
| Influencers | Low | [56% had negative skill, 28% had skill](https://ideas.repec.org/p/cpr/ceprdp/20204.html) |
| App charts and Steam | Low | No good study found, so this is only our judgement |

Job postings are not a source yet. They would start at low:
[they did predict sales growth](https://test2.ivey.uwo.ca/media/h01llll0/identifying-overvalued-stocks-with-corporate-job-postings.pdf),
but most of the evidence is from working papers.

Short interest goes only to the skeptic, so it has no level.
