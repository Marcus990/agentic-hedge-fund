-- Cash dividends in US dollars, for the stocks and funds whose results are measured.
CREATE TABLE dividends (
    id       TEXT PRIMARY KEY,
    symbol   TEXT NOT NULL,
    ex_date  TEXT NOT NULL,
    pay_date TEXT,
    amount   TEXT NOT NULL
) STRICT;

CREATE INDEX dividends_by_symbol ON dividends (symbol, ex_date);
