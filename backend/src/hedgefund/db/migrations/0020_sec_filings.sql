-- Filings found for followed companies. One row per symbol, because a company with two
-- share classes needs its facts under both. processed_at stays empty until the filing's
-- facts are stored, so an interrupted run picks up where it stopped.
CREATE TABLE sec_filings (
    accession_number TEXT NOT NULL,
    symbol           TEXT NOT NULL,
    cik              INTEGER NOT NULL,
    kind             TEXT NOT NULL,
    form             TEXT NOT NULL,
    filed_on         TEXT NOT NULL,
    public_on        TEXT NOT NULL,
    path             TEXT NOT NULL,
    processed_at     TEXT,
    last_error       TEXT,
    PRIMARY KEY (accession_number, symbol)
) STRICT;

CREATE INDEX sec_filings_pending ON sec_filings (public_on) WHERE processed_at IS NULL;

-- Which daily indexes were searched for which company. A newly followed company has no
-- rows, so its earlier days are searched too.
CREATE TABLE sec_index_days (
    day    TEXT NOT NULL,
    symbol TEXT NOT NULL,
    cik    INTEGER NOT NULL,
    PRIMARY KEY (day, symbol, cik)
) STRICT;
