-- Why a pitch got no order. A pitch with an order has no row.
CREATE TABLE pitch_blocks (
    pitch_id TEXT PRIMARY KEY REFERENCES research_records (id),
    reasons  TEXT NOT NULL
) STRICT;
