-- One row per weekday whose outcome is final. A day without a row is still pending.
CREATE TABLE price_days (
    day          TEXT PRIMARY KEY,
    status       TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    bar_count    INTEGER NOT NULL,
    retrieved_at TEXT NOT NULL,
    CHECK ((status = 'open') = (bar_count > 0))
) STRICT;

-- Unadjusted daily bars. Prices are whole millionths of a dollar, so they stay
-- exact and SQLite can aggregate them.
CREATE TABLE price_bars (
    day    TEXT NOT NULL REFERENCES price_days (day),
    symbol TEXT NOT NULL,
    open   INTEGER NOT NULL CHECK (open > 0),
    high   INTEGER NOT NULL CHECK (high > 0),
    low    INTEGER NOT NULL CHECK (low > 0),
    close  INTEGER NOT NULL CHECK (close > 0),
    volume INTEGER NOT NULL CHECK (volume >= 0),
    PRIMARY KEY (day, symbol)
) STRICT, WITHOUT ROWID;

CREATE TABLE stock_splits (
    id             TEXT PRIMARY KEY,
    symbol         TEXT NOT NULL,
    execution_date TEXT NOT NULL,
    split_from     TEXT NOT NULL,
    split_to       TEXT NOT NULL
) STRICT;

-- The date range that stock_splits is known to cover. At most one row.
CREATE TABLE split_coverage (
    only_row     INTEGER PRIMARY KEY CHECK (only_row = 1),
    since        TEXT NOT NULL,
    through      TEXT NOT NULL,
    retrieved_at TEXT NOT NULL
) STRICT;
