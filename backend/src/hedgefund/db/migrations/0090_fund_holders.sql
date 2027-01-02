-- How many large investors held each share at the end of the last two quarters. Only the
-- newest comparison is kept, because the files it comes from stay public.
CREATE TABLE fund_quarters (
    file         TEXT PRIMARY KEY,
    day          TEXT NOT NULL,
    day_before   TEXT NOT NULL,
    published_on TEXT NOT NULL,
    investors    INTEGER NOT NULL CHECK (investors > 0)
) STRICT;

CREATE TABLE fund_holders (
    symbol TEXT PRIMARY KEY,
    now    INTEGER NOT NULL CHECK (now >= 0),
    before INTEGER NOT NULL CHECK (before >= 0)
) STRICT, WITHOUT ROWID;
