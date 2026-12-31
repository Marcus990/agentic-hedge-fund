# Runbook

How to set up and operate the fund on your Mac. Everything is paper trading.
Run every command in `backend/`.

## Set up once

1. Install [uv](https://docs.astral.sh/uv/), then run `uv sync`.
2. Copy `.env.example` to `.env` and fill it in. Never commit it or paste keys into chat.

   | Setting | Needed | Where it comes from |
   |---|---|---|
   | `HEDGEFUND_ANTHROPIC_API_KEY` | Yes | Claude Console, with prepaid credit |
   | `HEDGEFUND_MASSIVE_API_KEY` | Yes | massive.com, free plan |
   | `HEDGEFUND_SEC_CONTACT_EMAIL` | Yes | Any address you read. It is sent to the SEC with every request |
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

## Connect the phone

1. `uv run python -m hedgefund serve` listens on this Mac only.
2. Put it behind private HTTPS with [Tailscale Serve](https://tailscale.com/kb/1312/serve):
   `tailscale serve 8787`. Never use Tailscale Funnel or a router port, which are public.
3. `uv run python -m hedgefund pair` shows a code for the app.

`devices` lists paired phones and `revoke DEVICE_ID` blocks a lost one.

## Run it automatically

Save this as `~/Library/LaunchAgents/hedgefund.daily.plist`, replacing the paths, then
run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/hedgefund.daily.plist`.
Times follow the Mac's clock. A Mac that was asleep runs the job when it wakes.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>hedgefund.daily</string>
  <key>WorkingDirectory</key><string>/PATH/TO/agentic-hedge-fund/backend</string>
  <key>ProgramArguments</key><array>
    <string>/PATH/TO/uv</string><string>run</string>
    <string>python</string><string>-m</string><string>hedgefund</string><string>run</string>
  </array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>7</integer></dict>
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>7</integer></dict>
    <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>7</integer></dict>
    <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>7</integer></dict>
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>7</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/Users/YOU/Library/Logs/hedgefund.log</string>
  <key>StandardErrorPath</key><string>/Users/YOU/Library/Logs/hedgefund.log</string>
</dict></plist>
```

## Costs

Model spending stops before it passes US$3 a day or US$30 a month. Change either in
`.env`. Each call reserves its worst case first, so a run can stop a little early.

## Limits of the paper account

- Fills use the last closing price. They ignore the bid-ask spread and how many shares
  were for sale, so real results would be somewhat worse.
- Stock splits change the number of shares held, but dividends, and the cash paid for part
  of a share, are not recorded.
- US market holidays are not known. An order made on one simply waits until 16:00.

## Backup

Everything lives in one SQLite file, `backend/data/hedgefund.db`. This makes a safe copy
even while the server runs:

```bash
sqlite3 data/hedgefund.db ".backup 'hedgefund-backup.db'"
```
