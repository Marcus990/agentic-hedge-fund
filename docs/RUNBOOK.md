# Runbook

How to set up and operate the fund on your Mac. Everything is paper trading.
Run every command in `backend/`.

## Set up once

1. Install [uv](https://docs.astral.sh/uv/), then run `uv sync`.
2. Copy `.env.example` to `.env` and fill it in. Never commit it or paste keys into chat.

   | Setting | Needed | Where it comes from |
   |---|---|---|
   | `HEDGEFUND_ANTHROPIC_API_KEY` | Unless you [use other models](#use-other-models) | Claude Console, with prepaid credit |
   | `HEDGEFUND_MASSIVE_API_KEY` | Yes, for prices and news | massive.com, free plan |
   | `HEDGEFUND_CONTACT_EMAIL` | Yes | Any address you read. It is sent to the SEC and to Wikimedia with every request |
   | `HEDGEFUND_ALPHA_VANTAGE_API_KEY` | No | alphavantage.co, free plan. Adds earnings dates |

3. Add practice money: `uv run python -m hedgefund deposit 10000`.

## Every trading day

```bash
uv run python -m hedgefund run
```

Run it before the market opens, at about the same time each day, because some trend
sources publish only the present moment. Orders wait for approval until 16:00 in New York.

- **The first run takes over an hour.** It collects a year of prices at the free plan's
  5 requests a minute. It can be stopped and started again without losing anything.
- **Coverage grows over the first weeks.** Each run reads the figures of up to 400
  companies, the most traded first. Trend signals need about five weeks of daily runs.
- **Zero ideas is normal.**

`uv run python -m hedgefund status` shows every step of the latest run:

| Result | Meaning |
|---|---|
| `complete` | Every step worked |
| `incomplete` | An optional source was missing. The ideas are still usable |
| `failed` | A required step failed, so no new order was made. Fix the cause and run again |

## Creators you follow

```bash
uv run python -m hedgefund creator-call "Creator name" ACME bullish https://link.to/the/video
```

Log a call soon after it is made, and add `--sponsor` if they disclosed one. A call only
brings a stock to the team's attention. It is never evidence for buying, and the creator is
scored on what happens next. A logged call cannot be changed.

## Install the iPhone app

The app is not in the App Store, so your Mac builds it. You need:

- Xcode 26.4 or later, which may ask for a newer macOS first
- Node 24
- [CocoaPods](https://guides.cocoapods.org/using/getting-started.html)
- plenty of free disk space, because Xcode and the build files take many gigabytes
- an iPhone with Face ID and a passcode, and an Apple account

Then:

1. In Xcode, add your Apple account in the settings under Accounts.
2. Connect the iPhone with a cable, tap Trust, and turn on Developer Mode under
   Settings > Privacy & Security.
3. In `mobile/`, run `npm ci`, then `npx expo run:ios --device --configuration Release`.
   Choose your iPhone, and your own team if you are asked.
4. If the iPhone refuses to open the app, trust your account under
   Settings > General > VPN & Device Management.

If Apple says that the app identifier is taken, change `bundleIdentifier` in
`mobile/app.json` on your Mac only. The build creates `mobile/ios/`, which holds your
team ID. Git ignores it. Commit neither.

With a free Apple account the app stops opening after seven days. Run step 3 again.
Expo Go does not work, because it cannot use Face ID for the approval key.

## Connect the phone

1. `uv run python -m hedgefund keep-serving` starts the server, which listens on this Mac
   only. It starts again when you log in or if it stops. Run the command again after you
   update the code, and `keep-serving --off` to stop it. `serve` runs it in the terminal
   instead.
2. Put it behind private HTTPS with [Tailscale Serve](https://tailscale.com/kb/1312/serve):
   `tailscale serve 8787`. Never use Tailscale Funnel or a router port, which are public.
3. Install Tailscale on the iPhone too, with the same Tailscale account.
4. `uv run python -m hedgefund pair` shows a QR code. Point the iPhone's camera at it,
   open Paper Fund, check the address and tap Pair. You can also enter the address and
   the code by hand.

`devices` lists paired phones and `revoke DEVICE_ID` blocks a lost one.

## Connect moomoo

`uv run python -m hedgefund connect-moomoo` opens moomoo's own sign-in page. Choose
your accounts, tick **Market Quote** and **Trade Query**, and confirm within 20 minutes.
moomoo may first ask you to verify the browser in its iPhone app. This asks only for
permission to read, and refuses a connection that could place an order.

`uv run python -m hedgefund connect-moomoo --allow-orders` also asks for **Trade
Execution**. Real orders still need turning on in the app, and your Face ID on each one.
Run the command without `--allow-orders` to go back to reading only.

If moomoo's page answers with code `-12009`, open the link in another browser or in a
private window.

The sign-in is kept in `~/.hedgefund/moomoo.json`, which only your user can read. It is
not in the repository, the database or a backup of either. moomoo ends it after about two
weeks, and then you run the same command again. You can also end it in moomoo's console.

## Real orders

They are off until you do both of these:

1. Run `connect-moomoo --allow-orders` and tick **Trade Execution** at moomoo.
2. In the app, open all accounts, tap the three dots next to the real one, and turn on
   real orders. You choose the most for one order and for one day, and confirm with Face ID.

Then you can sell from a holding, and the next daily run also sizes its ideas for this
account. Nothing is sent until you approve that exact order with Face ID. Ideas to buy
also have to reach the smallest order in your preferences, which is US$400 at first. Start
with one small sale or purchase, and compare it with the moomoo app.

If an order says **Check this order in moomoo**, its result is unknown. Look for it there
before you trade that stock again. To stop, turn real orders off or use the kill switch.
Neither can cancel an order that moomoo already has; do that in the moomoo app.

## Run it automatically

```bash
uv run python -m hedgefund schedule
```

The team then runs Monday to Friday at 7:00 on the Mac's clock. If that run fails, it tries
again at 8:00 and 9:00. `schedule --off` stops it.

- The Mac has to be on, and you have to be logged in. A Mac that was asleep runs the team
  when it wakes, and stays awake until the run is done unless you close the lid.
- The phone sees the results only while the server is running. See
  [Connect the phone](#connect-the-phone).
- What the run prints goes to `~/Library/Logs/hedgefund.log`.
- Run `schedule` again if you move this folder.

## Use other models

Agents work with any Claude model in the price table, and with any provider that offers an
OpenAI-style chat API, including models that run on this Mac.

1. Copy `models.example.toml` to `models.toml` and describe each model: its address, name
   and prices, from the provider's own pages. The budget relies on those prices.
2. In `.env`, set `HEDGEFUND_MODELS_FILE=models.toml` and add the keys:
   `HEDGEFUND_MODEL_API_KEYS='{"example": "your key"}'`.
3. Set `HEDGEFUND_RESEARCH_MODEL` or `HEDGEFUND_DECISION_MODEL` to the name you chose.

Each provider sees the research it is sent, so read its data policy first. Every model has
to pass the same checks. A Claude key is needed only while a Claude model is in use.

### Use your Claude plan

A Pro or Max plan can run the team through Claude Code on your own Mac, without an API key.

1. Install Claude Code and sign in with `claude auth login --claudeai`.
2. Set `HEDGEFUND_RESEARCH_MODEL=plan:claude-sonnet-5-6` and
   `HEDGEFUND_DECISION_MODEL=plan:claude-opus-5-6`. If `claude` is not on your path, put its
   full path in `HEDGEFUND_CLAUDE_COMMAND`.

Runs share your plan's limits with everything else you do with Claude, and stop when the plan
has no more to give. The budget counts them as free. This is only for your own use: if other
people ever use the app, [Anthropic's terms](https://code.claude.com/docs/en/legal-and-compliance)
ask for an API key.

### Test with Codex on this Mac

Check that `codex login status` reports a ChatGPT sign-in. Set both
`HEDGEFUND_RESEARCH_MODEL` and `HEDGEFUND_DECISION_MODEL` to `codex:gpt-6.3-astra`
in the private backend environment file. For scheduled runs set `HEDGEFUND_CODEX_COMMAND`
to the full path from `which codex`. Check that path again after moving the app.

Research shares your Codex allowance. The fund tracks tokens and records zero API
cost for this mode. A failed sign-in or exhausted plan stops the run. There is no
fallback to another provider. Restore the two previous model names to switch back.

### Choose a model for each agent

Open **Agents → AI Models** on the paired phone. The team default overrides both
Mac settings. An individual choice takes priority over the team default, even
when the two choices match. Choose **Follow team default** to remove one override.
Choose **Use Mac settings** for the team to restore the two environment defaults.

A run reads its choices once at startup. The phone can only select local plan
models. Sign in on the Mac before selecting a plan. If a plan fails, the fund
does not switch providers. The Performance Desk is calculated by code.

### Compare models

```bash
uv run python -m hedgefund benchmark claude-sonnet-5-6 my-model --companies 3
```

Every model repeats the analysts' and the skeptic's work on companies that a daily run has
already studied, from the same facts. Nothing is added to your research. The report shows
how many answers passed the checks, what went wrong, and the cost and time per answer.

- It spends from the same daily budget, so run it after the day's research.
- A few companies show only large differences. Try more before you choose.
- It cannot show which model picks better stocks. That takes months of finished ideas.

## Costs

Model spending stops before it passes US$3 a day or US$30 a month. Change either in
`.env`. Each call reserves its worst case first, so a run can stop a little early.

## Limits of the paper account

- Fills use the last closing price. They ignore the bid-ask spread and how many shares
  were for sale, so real results would be somewhat worse.
- Dividends are added to the cash on the day they are paid, after the 15% that the United
  States keeps, also in a TFSA. Results count them for the picks and for the index.
- Stock splits change the number of shares held, but the cash paid for part of a share is
  not recorded.
- Market holidays and early closes are known. A closing announced at short notice, such as for
  a storm, is not: an order then waits and expires unfilled.

## Backup

Everything lives in one SQLite file, `backend/data/hedgefund.db`. This makes a safe copy
even while the server runs:

```bash
sqlite3 data/hedgefund.db ".backup 'hedgefund-backup.db'"
```
