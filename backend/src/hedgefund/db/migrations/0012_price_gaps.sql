-- Days for which the source had only part of the market, and when that was first seen.
CREATE TABLE price_gaps (
    day        TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL
) STRICT;
