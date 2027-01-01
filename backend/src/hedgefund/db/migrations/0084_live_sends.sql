-- Written before a real order is sent, and kept for good. The primary key means that no
-- order can be sent twice, whatever happens in between.
CREATE TABLE live_sends (
    ticket_id TEXT PRIMARY KEY REFERENCES order_tickets (id),
    sent_at   TEXT NOT NULL
) STRICT;

CREATE TRIGGER live_sends_are_signed_live_orders BEFORE INSERT ON live_sends
WHEN NOT EXISTS (
    SELECT 1 FROM order_tickets
    JOIN ticket_decisions ON ticket_decisions.ticket_id = order_tickets.id
    WHERE order_tickets.id = NEW.ticket_id AND order_tickets.mode = 'live'
      AND ticket_decisions.decision = 'approve'
)
BEGIN
    SELECT RAISE(ABORT, 'only a signed live order can be sent');
END;

-- The newest change decides. Without one, or after "off", it holds no limits.
CREATE TRIGGER live_sends_need_live_trading BEFORE INSERT ON live_sends
WHEN (
    SELECT largest_order FROM live_trading_changes
    WHERE account_id = (SELECT account_id FROM order_tickets WHERE id = NEW.ticket_id)
    ORDER BY id DESC LIMIT 1
) IS NULL
BEGIN
    SELECT RAISE(ABORT, 'real orders are off for this account');
END;

CREATE TRIGGER live_sends_no_update BEFORE UPDATE ON live_sends
BEGIN
    SELECT RAISE(ABORT, 'live sends are append-only');
END;

CREATE TRIGGER live_sends_no_delete BEFORE DELETE ON live_sends
BEGIN
    SELECT RAISE(ABORT, 'live sends are append-only');
END;
