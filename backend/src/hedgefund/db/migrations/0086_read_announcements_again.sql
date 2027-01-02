-- Announcements read before now were stored without their text. Reading them once more adds
-- it and leaves the facts that are already stored as they are.
UPDATE sec_filings SET processed_at = NULL WHERE kind = '8-K';
