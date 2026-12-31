-- Companies whose research was finished, up to the portfolio manager's answer.
-- Work cut short by an outage or the budget has no row, so it is done again.
CREATE TABLE studies (
    run_id      TEXT NOT NULL REFERENCES research_runs (id),
    symbol      TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    PRIMARY KEY (run_id, symbol)
) STRICT;
