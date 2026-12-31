-- One row per successful, complete reading of a source's series for a day.
-- A failed collection stores nothing, so a missing day always means "unknown".
CREATE TABLE trend_snapshots (
    source      TEXT NOT NULL,
    series      TEXT NOT NULL,
    day         TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    PRIMARY KEY (source, series, day)
) STRICT, WITHOUT ROWID;

CREATE TABLE trend_readings (
    source TEXT NOT NULL,
    series TEXT NOT NULL,
    item   TEXT NOT NULL,
    day    TEXT NOT NULL,
    label  TEXT NOT NULL,
    value  TEXT NOT NULL,
    PRIMARY KEY (source, series, item, day),
    FOREIGN KEY (source, series, day) REFERENCES trend_snapshots (source, series, day)
) STRICT, WITHOUT ROWID;

-- These sources publish no history, so a lost row could never be collected again.
CREATE TRIGGER trend_snapshots_keep_rows BEFORE DELETE ON trend_snapshots
BEGIN
    SELECT RAISE(ABORT, 'trend snapshots are append-only');
END;

CREATE TRIGGER trend_snapshots_keep_values BEFORE UPDATE ON trend_snapshots
BEGIN
    SELECT RAISE(ABORT, 'trend snapshots are append-only');
END;

CREATE TRIGGER trend_readings_keep_rows BEFORE DELETE ON trend_readings
BEGIN
    SELECT RAISE(ABORT, 'trend readings are append-only');
END;

CREATE TRIGGER trend_readings_keep_values BEFORE UPDATE ON trend_readings
BEGIN
    SELECT RAISE(ABORT, 'trend readings are append-only');
END;

CREATE INDEX trend_readings_by_day ON trend_readings (source, series, day);
