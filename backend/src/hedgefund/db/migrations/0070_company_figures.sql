-- The newest figures per company for the market screen. `body` is NULL when the SEC has
-- nothing usable, so the same company is not asked for again every day.
CREATE TABLE company_figures (
    symbol       TEXT PRIMARY KEY,
    cik          INTEGER NOT NULL,
    body         TEXT,
    retrieved_at TEXT NOT NULL
) STRICT;
