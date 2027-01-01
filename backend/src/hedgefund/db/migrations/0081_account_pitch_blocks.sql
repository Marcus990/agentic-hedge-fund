-- The rules judge a pitch for each account by itself, so each keeps its own reasons.
CREATE TABLE account_pitch_blocks (
    account_id TEXT NOT NULL REFERENCES accounts (id),
    pitch_id   TEXT NOT NULL REFERENCES research_records (id),
    reasons    TEXT NOT NULL,
    PRIMARY KEY (account_id, pitch_id)
) STRICT;

INSERT INTO account_pitch_blocks
SELECT '00000000-0000-4000-8000-000000000001', pitch_id, reasons FROM pitch_blocks;

DROP TABLE pitch_blocks;
ALTER TABLE account_pitch_blocks RENAME TO pitch_blocks;
