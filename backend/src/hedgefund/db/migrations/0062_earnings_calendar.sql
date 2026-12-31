-- The whole expected earnings calendar as it looked on each day. Keeping every
-- version shows when a company moves its date, which can be news in itself.
CREATE TABLE earnings_snapshots (
    day          TEXT PRIMARY KEY,
    retrieved_at TEXT NOT NULL
) STRICT, WITHOUT ROWID;

CREATE TABLE earnings_dates (
    day        TEXT NOT NULL REFERENCES earnings_snapshots (day),
    symbol     TEXT NOT NULL,
    period_end TEXT NOT NULL,
    report_on  TEXT NOT NULL,
    timing     TEXT,
    estimate   TEXT,
    currency   TEXT NOT NULL,
    PRIMARY KEY (symbol, day, period_end, report_on)
) STRICT, WITHOUT ROWID;

CREATE INDEX earnings_dates_by_day ON earnings_dates (day);

CREATE TRIGGER earnings_snapshots_keep_values BEFORE UPDATE ON earnings_snapshots
BEGIN
    SELECT RAISE(ABORT, 'earnings snapshots are immutable');
END;

CREATE TRIGGER earnings_dates_keep_values BEFORE UPDATE ON earnings_dates
BEGIN
    SELECT RAISE(ABORT, 'earnings snapshots are immutable');
END;
