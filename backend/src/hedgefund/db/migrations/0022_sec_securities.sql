-- What the SEC says about each symbol. The industry code and exchange are kept as the SEC
-- gives them, so a better sector mapping applies without collecting anything again.
CREATE TABLE sec_securities (
    symbol       TEXT PRIMARY KEY,
    cik          INTEGER NOT NULL,
    sic          INTEGER,
    exchange     TEXT,
    retrieved_at TEXT NOT NULL
) STRICT;
