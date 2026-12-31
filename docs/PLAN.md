# Agentic hedge fund for a TFSA: the plan

*Draft 3, December 31, 2026: approvals happen in an iPhone app with Face ID, and texts are optional. Limits marked "starting default" are design judgements you can change, not proven optimums. This is a system design, not investment, tax or legal advice.*

## 1. The idea in one minute

A small AI research team studies US-listed stocks. Each research agent covers one area and reports to a portfolio manager agent. A skeptic argues against every idea, and coded risk rules can block it. You make the final decision on every trade.

**Research like a fund, trade like a patient investor.** The team looks every day but usually recommends nothing.

What the research says to expect:

- **There is no solid evidence that AI agent teams reliably beat an index fund.** In a [2004–2024 test](https://arxiv.org/html/2505.07078v5), buy-and-hold beat both AI trading agents tested.
- **More agents isn't automatically better.** In [one 27-month test](https://arxiv.org/html/2602.23330), removing several of the agents improved results. Each of ours has to earn its place.
- **Most public signals are small.** Across 97 known signals, returns were [58% lower after publication](https://www.gwern.net/doc/economics/2016-mclean.pdf).

So most of the account stays in a broad index ETF, and the agents manage a small slice.

## 2. How the fund is organized

```
                      DATA STEWARD (code)
              collects, timestamps and checks facts
                               |
                        SCREENER (code)
                  whole market -> 30-50 -> up to 5
                               |
     +------------+------------+------------+-------------+
     |            |            |            |             |
Fundamentals   Filings &    Catalyst      Trend       Creator &
  Analyst      Insiders     Analyst       Scout      Crowd Analyst
     |            |            |            |             |
     +------------+------------+------------+-------------+
                               |   (scored separately)
                            SKEPTIC
                               |
                       PORTFOLIO MANAGER
                               |
                RISK OFFICER + TFSA CHECK (code, hard veto)
                               |
                              YOU
                               |
                     EXECUTION DESK (code)
                               |
        POSITION MONITOR  ->  PERFORMANCE REVIEWER
```

### What we copy from real funds, and what we don't

| Copy | Leave out |
|---|---|
| Specialists who own one area | Borrowed money and short selling |
| Written pitches with reasons to sell | Fast trading |
| Risk separate from the portfolio manager | Automatic cuts after small losses |
| A real process for selling | Firing or promoting on short track records |
| A log of every decision, including rejected ideas | Expensive private data |

Selling gets its own agent because [one study](https://econpapers.repec.org/RePEc:nbr:nberwo:29076) found professional managers bought well, but their sells did worse than random selling.

## 3. The AI agents

Agents get prepared data packs. None of them can place orders, change limits or see passwords. Code does all the math.

### 3.1 Fundamentals Analyst

- **Responsible for:** whether this is a good business at a sensible price.
- **Data in:** revenue, profit, cash flow, debt and share count from SEC filings, plus price.
- **How:** code pulls the SEC's free [company data](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) and calculates every ratio. The agent also gets the relevant 10-K and 10-Q sections.
- **Why:** profitability is one of the better-supported signals and needs little trading.
- **Contributes:** the core case, three valuation scenarios (bad, expected, good) and accounting warnings.
- **Limits:** no analyst price targets in its data, because AI models tend to [follow ratings they're shown](https://arxiv.org/abs/2605.09106).

### 3.2 Filings & Insiders Analyst

- **Responsible for:** what executives and major owners are doing, and what companies quietly disclose.
- **Data in:** Form 4 (insider trades), 8-K (major events), 13D (activist stakes), and later year-over-year wording changes in annual reports.
- **How:** code checks the SEC's nightly index, keeps open-market purchases, and drops grants and pre-scheduled trades where the filing identifies them.
- **Why:** several insiders buying together has decent research support. Lone buys, routine trades and sales say much less.
- **Contributes:** insider-buying clusters, dated events and disclosure warnings.
- **Limits:** a 13D alone isn't a buy reason, because much of the price jump usually comes before we could act.

### 3.3 Catalyst Analyst

- **Responsible for:** what could change the market's mind, and when.
- **Data in:** earnings dates, recent earnings results and company news. Later: FDA, clinical trial and government contract data.
- **How:** Alpha Vantage's earnings calendar once a day; Finnhub news for shortlisted names only.
- **Why:** a good idea needs a reason to work, and you shouldn't buy the day before earnings by accident.
- **Contributes:** a dated list of events, and what is already widely known.
- **Limits:** news can't trigger a buy without a filing, company release or second independent source. Fabricated news fooled AI trading systems [62% of the time](https://arxiv.org/html/2610.26438v2) in one study.

### 3.4 Trend Scout

- **Responsible for:** products and apps taking off before it shows up in earnings.
- **Data in:** Apple app charts, app rating counts, Steam player counts and Wikipedia page views. Where relevant: job postings, developer downloads and website rankings.
- **How:** free public feeds, saved daily. **Apple charts and Steam counts have no history we can download, so collection should start early.**
- **Why:** this is the creative edge. Studies link app downloads, web traffic and product searches to later sales or earnings, but the best ones used paid data. Our free version is unproven.
- **Contributes:** early leads, each linked from product to parent company to ticker.
- **Limits:** it must estimate whether the product matters to the company's revenue. If that isn't disclosed, it says "unknown".

### 3.5 Creator & Crowd Analyst

- **Responsible for:** what investing creators are pitching, and whether a stock is overhyped.
- **Data in:** links and notes you forward, newsletters you subscribe to, and later a small capped list of X accounts.
- **How:** each call is logged with creator, ticker, stance and date, then compared with the S&P 500 after 1, 3 and 6 months. No score is shown until a creator has about 30 calls.
- **Why:** creators are good for ideas but weak as proof. In [one study of 231 YouTube channels](https://businessthink.unsw.edu.au/articles/financial-influencers-investment-advice-risk), the median one-year portfolio trailed the S&P 500 by 43 points.
- **Contributes:** new names to research, sponsorship flags and hype warnings.
- **Limits:** it can **never** count as evidence for buying.

**BD Investing** would be the first creator tracked. The app can't automatically read his videos: YouTube only lets [people who can edit a video](https://developers.google.com/youtube/v3/docs/captions/download) download its captions through the API. You'd forward the link with a quick note such as "BD bullish on XYZ". YouTube's rules also ban [building new metrics from its API data](https://developers.google.com/youtube/terms/developer-policies), so scores would come from your notes and newsletters instead.

### 3.6 Skeptic

- **Responsible for:** the strongest case against each finalist.
- **Data in:** the same facts, the draft case, short interest from FINRA and existing holdings.
- **How:** one structured written rebuttal, not a back-and-forth debate. Open debate between AI agents often costs more without improving answers.
- **Why:** agents running on the same model can share blind spots. I found no direct test of this exact setup in finance, so we'll measure it.
- **Contributes:** the bear case, missing evidence and specific conditions that would prove the idea wrong.
- **Limits:** no veto, but the portfolio manager must answer it in writing.

### 3.7 Portfolio Manager

- **Responsible for:** comparing finalists with each other, your holdings, cash and simply buying the index.
- **Data in:** all scorecards, the skeptic's memo, your current portfolio and preferences.
- **How:** it sees reports only after every analyst has scored separately.
- **Why:** someone has to weigh the whole picture and say no.
- **Contributes:** 0–3 ideas a day, **usually 0**, each with a reason, risk, suggested size and exit conditions.
- **Limits:** it can't override risk rules or place orders.

### 3.8 Position Monitor

- **Responsible for:** everything you already own.
- **Data in:** the original reason for buying, exit conditions, new filings, earnings and price.
- **How:** code checks triggers daily. The agent only runs when something fires.
- **Why:** selling is where good investors often slip.
- **Contributes:** a hold, trim or sell memo.
- **Limits:** a price drop triggers a review, not an automatic sale.

### 3.9 Performance Reviewer

- **Responsible for:** whether the fund, and each agent, is actually helping.
- **Data in:** every idea, including skipped and rejected ones, plus index returns and costs.
- **How:** code calculates results; the agent writes a monthly review.
- **Why:** it keeps us honest and tells us what to cut.
- **Contributes:** a monthly scorecard and suggested changes for you to approve.

## 4. The coded departments

These are ordinary code because they need to be exact and shouldn't be open to persuasion.

| Department | Job | Power |
|---|---|---|
| **Data Steward** | Collects data, records source and time, rejects stale or unsupported numbers | Can block an idea |
| **Screener** | Narrows the market using trading volume, price momentum, profitability, value and debt, plus leads from the scouts | Picks what gets researched |
| **Risk Officer** | Enforces position, sector and trade limits | **Hard veto** |
| **TFSA Check** | Allows only permitted US-listed stocks and ETFs; tracks trade frequency and holding time | **Hard veto on buys; warns on sells** |
| **Execution Desk** | Sends the exact order you approved to moomoo | Only after approval |
| **Notifier** | Tells you the daily update is ready | None; it can't accept approvals |

## 5. How an idea becomes a trade

1. **Overnight:** collect filings, prices and trend data.
2. **Screen:** cut the market to 30–50 names, then up to 5 with something new.
3. **Research:** each analyst scores separately from 1 to 5, with sources and confidence.
4. **Evidence test:** the idea needs **two independent types of evidence, at least one from hard data**. Momentum and news about the same event count once. Creator hype counts as zero.
5. **Challenge:** the skeptic writes the case against.
6. **Decision:** the portfolio manager picks or passes.
7. **Checks:** code verifies the numbers, then applies the risk and TFSA rules.
8. **Notify:** your phone tells you the daily update is ready before the market opens.
9. **Approve in the app:** you review the idea and confirm with Face ID. Approval covers one exact stock, quantity and limit price, and the order stays open until the market closes that day. The Face ID request itself lasts two minutes, and every risk rule is checked again when you approve.
10. **After:** the monitor watches it and the reviewer scores it.

### What every pitch must contain

What the company does; what the market may be missing; evidence with links and dates; upcoming events; bad, expected and good values; the best argument against; what would make us sell; review date; suggested size; overlap with what you own; what we don't know.

### Example notification

> **Your daily update is ready: 1 new idea.** Open the app to review.

## 6. Data sources

| Source | Used by | Cost | Phase |
|---|---|---|---|
| SEC EDGAR | Fundamentals, Filings, Monitor | Free | 1 |
| Massive daily prices for the whole US market | Screener | Free plan, 5 requests a minute, 2 years of history | 1 |
| moomoo | Portfolio, live quotes, paper and live orders | No separate API fee found | 1 |
| Alpha Vantage earnings calendar | Catalyst | Free tier; needs testing | 1 |
| FINRA short interest | Skeptic | Free | 1 |
| Apple charts, Steam, Wikipedia | Trend Scout | Free | 1 (collect only) |
| Finnhub news | Catalyst | Free, personal use | 2 |
| Forwarded links and newsletters | Creator & Crowd | Free | 2 |
| Job boards, developer downloads, website rankings | Trend Scout | Free; check each source's terms | 2 |
| Annual report wording changes | Filings, Skeptic | Free | 3 |
| Google Trends | Trend Scout | Must apply for access | 3 |
| FDA, clinical trials, government contracts | Catalyst | Free | 3 |
| X, small list of accounts | Creator & Crowd | About US$5 per 1,000 posts | 3, if useful |

**Skipped for now:** Reddit (closing its public access), StockTwits, automated TikTok or Instagram collection, unofficial YouTube transcript tools, and copying hedge fund or Congress trades. The reasons are access rules, stale data or weak evidence.

## 7. Portfolio rules (starting defaults)

| Rule | Default |
|---|---|
| Index ETF / agent picks | **90/10 at launch**, up to 80/20 if you choose |
| Number of picks | 0–2 at $5k, 2–4 at $10k, 4–8 at $25k or more, only as the pick slice allows |
| Position size | 3–5% when bought; up to 10% on a very small account |
| Sector limit | Picks in one sector total no more than 10% of the account |
| Smallest order | About US$400, so buy and sell fees stay near 1% |
| Yearly orders | Aim for 12 or fewer; pause buys at 24 |
| Weekly brake | Warn at 3 trades; pause buys at 5 |
| Expected hold | 6 months or more |
| Price review | Down 20%, or 15% behind the index ETF. The app asks you to look; it never sells |
| Sell reasons | The original case broke, a risk limit was hit, or there's a clearly better use after costs |
| Emergency brake | Pause new picks if the pick slice trails the index by 15 points |
| Never allowed | Options, margin, short selling, over-the-counter stocks, very small companies |

The yearly limit is new. Five trades a week would cost roughly US$517 a year in minimum fees, about 10% of a US$5,000 account, and add to the risk of the CRA treating the account as a trading business. **There is no official safe number of TFSA trades**, so these limits are only cautious choices.

## 8. Personalizing it

The research stays the same for everyone. A separate personal layer decides what fits one account.

| Preference | What it changes |
|---|---|
| Time horizon | Under 3 years: no stock picks. 3–5 years: up to 10%. Over 5: up to 20% |
| Comfort with losses, and ability to afford them | The lower of the two sets the limit |
| Current holdings | Counts toward sector and position limits |
| Exclusions | Removed before research |
| Contributions | Go to the index ETF first; you enter your own TFSA room |
| Account size | Sets the number of picks and smallest order |
| Text frequency | Daily, only when there's an idea, or weekly |

## 9. Scoring the team

- **Score for each idea:** its return minus the S&P 500 ETF's return over the same dates, minus costs. The main check is at 3 months.
- **Everything counts:** picks you skipped and ideas the manager rejected are scored too.
- **Three comparisons:** the full team, a single-agent version and the simple screener alone. If the full team doesn't add value, we simplify it.
- **Agent influence:** all equal for at least 6 months and about 50 independent finished ideas. After that, changes are small and quarterly.
- **Immediate suspension:** made-up data or broken rules, not a losing streak.

**Eight weeks of paper trading can show that the system works and follows its rules. It can't show that it beats the market.** Even a strong 1% edge per idea would take roughly 785 independent ideas to confirm.

## 10. The app, approvals and notifications

The app is the dashboard, and the only place a trade can be approved. Notifications only tell you to look.

### Screens

| Screen | What it shows |
|---|---|
| **Today** | New ideas or "nothing new today", with the reason, risks, skeptic's case, and Approve or Skip |
| **Portfolio** | Total value, holdings, gain or loss, index comparison, and why you own each stock |
| **Team** | What each agent found, its track record, and full team vs simple screener vs index |
| **Activity** | Every idea, approval, order and trade count |
| **Settings** | Risk level, exclusions, limits, notifications and the kill switch |

### What kind of app

**A React Native app built with Expo, starting on iPhone.** It can require Face ID itself with no passcode fallback, and keep the approval key on the phone. The agents, data and moomoo connection stay on your Mac, and the phone reaches them through a private network such as [Tailscale](https://tailscale.com/kb/1312/serve), not the open internet.

With a free Apple account the app [expires after 7 days](https://developer.apple.com/support/compare-memberships/) and has to be reinstalled. A paid membership fixes that and is needed for push notifications.

### How approval works

1. The app shows the exact order: stock, buy or sell, quantity, limit price and expiry.
2. You confirm with Face ID, which unlocks an approval key stored only on your phone. The app uses it to sign that exact order.
3. The Mac checks that the approval matches that exact order and hasn't been used or expired.
4. It rechecks the price, your cash and the risk rules, then sends the order.
5. You get a notification that it was sent, filled or rejected.

### What this protects against

| Threat | Result |
|---|---|
| Someone takes over your phone number | Can't approve anything, because texts have no power |
| Fake text or notification | Can't approve anything. Open the app from its icon, not from a link |
| Order changed after you approve | Rejected, because the approval no longer matches |
| Someone has your phone **and** passcode | They can't approve with the passcode alone. If they add their own Face ID, the approval key stops working |
| Someone gets into your Apple account | The approval key isn't synced, so they don't get it |
| Someone controls your Mac | **The biggest remaining risk**, because the Mac connects to moomoo |

Nothing is impossible to hijack, so there are backups: limits on order size and orders per day, a list of allowed stocks, a kill switch, and moomoo trading kept locked except when you're placing an approved order. Adding a new device or raising a limit would need confirmation on the Mac.

### Notifications

- **Main:** app notifications, which appear on your lock screen like a text. These need the paid Apple membership.
- **Optional:** iMessage or Twilio texts saying only that an update is ready. This makes Twilio non-essential. Its Canadian rules still apply, so we'd describe the app honestly and get its answer first.

## 11. Technology and cost

- **Runs on:** your Mac, using Python, one SQLite database file and a private connection to the iPhone app. The Mac must be awake for scheduled runs, and moomoo's OpenD app must be open for moomoo data and orders.
- **Agents communicate** through saved, structured reports, not a group chat. Every number links to a stored source.
- **Models:** Sonnet 5.6 for research; Opus 5.6 for the skeptic and portfolio manager.
- **Safety:** outside text is treated as untrusted, agents have no order access, keys stay in a local settings file, and there's a kill switch.

| Monthly cost | Estimate |
|---|---|
| Claude | About US$25–35, assuming 5 stocks researched each trading day |
| Notifications | US$0; about US$7–9 if we add Twilio later |
| Core data | US$0 at first |

The Claude figure is my estimate from assumed usage, and extra AI reasoning could raise it. **On a small account this matters:** US$30 a month is 3.6% a year of US$10,000, and 36% of a US$1,000 pick slice. To cut it, only research stocks when something new happens, and set a hard monthly limit. At that size, treat the cost as paying to build and learn, not something the picks will probably earn back.

## 12. Build order

| Phase | What gets built | Ready when |
|---|---|---|
| **0. Checks** | Ask moomoo about app-placed TFSA orders; get API keys | Keys work. moomoo's answer is only needed for phase 6 |
| **1. Foundation** | Read-only moomoo connection, database, SEC and price data, screener, daily trend snapshots | Data arrives correctly 5 trading days in a row |
| **2. Core team** | Fundamentals, Filings, Skeptic, Portfolio Manager, Risk Officer and TFSA Check | Every number in 20 test pitches traces to a source |
| **3. App** | The five screens, Face ID approval and notifications | Changed, reused and expired approvals are all rejected |
| **4. Full team** | Catalyst, Trend Scout, Creator & Crowd, Monitor, Reviewer | They run without a say in picks first |
| **5. Paper trading** | At least 8 weeks | No rule breaches or duplicate orders |
| **6. Live, small** | Real orders with Face ID approval and strict caps | moomoo confirms in writing; you place the first order |

The Trend Scout and Creator agents start by observing. They get a say once their data proves reliable.

## 13. Offering it to other people

**Personalized picks for other people's TFSAs are what most clearly point to adviser registration in Canada.** Being free, using AI or adding a disclaimer doesn't remove that risk.

1. **You only:** build and prove it.
2. **Friends run their own copy:** their keys, their accounts, no shared picks. Get a short legal consult first.
3. **Same general research for everyone:** no personal details and no trading. Needs legal sign-off, and Ontario has its own rules.
4. **Personalized or placing orders:** through a registered firm, or by becoming one.

Data licences change too. [Massive](https://massive.com/legal/market-data-terms-of-service) and [Finnhub](https://finnhub.io/terms-of-service) personal plans don't allow serving other people. Keeping general research separate from the personal layer makes this easier later.

## 14. Still unknown

- Whether Twilio allows texts, if we still want them.
- How well notifications and Face ID work on your own iPhone, which needs a real test.
- Whether moomoo Canada allows app-placed orders in a TFSA after you approve each one.
- Whether the agents add anything over a simple screen or an index fund.
- Whether free trend data is good enough to be useful.
- Whether Alpha Vantage's free tier covers the data we need.
- Which small design choices need changing once real data arrives.

## How this was checked

Six research agents covered fund structure, AI trading systems, hard data, alternative data, portfolio risk, and texting and legal rules. I rechecked the Twilio, Massive, Finnhub and YouTube terms at the source. Other findings come from the agents' reports. Many academic papers were read only as summaries, and most published returns come from strategies that also short stocks, so a buy-only account should expect less.
