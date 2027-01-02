-- Trades that members of the US House reported. A report is read once and never changes:
-- a correction arrives as a report of its own.
CREATE TABLE congress_reports (
    id           TEXT PRIMARY KEY,
    member       TEXT NOT NULL,
    published_on TEXT NOT NULL
) STRICT;

CREATE TABLE congress_trades (
    report_id TEXT NOT NULL REFERENCES congress_reports (id),
    symbol    TEXT NOT NULL,
    side      TEXT NOT NULL CHECK (side IN ('bought', 'sold')),
    traded_on TEXT NOT NULL,
    amount    TEXT NOT NULL,
    PRIMARY KEY (report_id, symbol, side, traded_on, amount)
) STRICT, WITHOUT ROWID;

CREATE INDEX congress_trades_by_symbol ON congress_trades (symbol, traded_on);
