-- Which account at the broker a live account stands for. One each way, so that the
-- same money never shows up twice.
CREATE TABLE broker_links (
    account_id        TEXT PRIMARY KEY REFERENCES accounts (id),
    broker            TEXT NOT NULL CHECK (broker = 'moomoo'),
    broker_account_id TEXT NOT NULL,
    linked_at         TEXT NOT NULL,
    UNIQUE (broker, broker_account_id)
) STRICT;

CREATE TRIGGER broker_links_are_for_live_accounts BEFORE INSERT ON broker_links
WHEN (SELECT mode FROM accounts WHERE id = NEW.account_id) IS NOT 'live'
BEGIN
    SELECT RAISE(ABORT, 'only a live account can be linked to a broker');
END;

CREATE TRIGGER broker_links_are_final BEFORE UPDATE ON broker_links
BEGIN
    SELECT RAISE(ABORT, 'a link to a broker never changes');
END;
