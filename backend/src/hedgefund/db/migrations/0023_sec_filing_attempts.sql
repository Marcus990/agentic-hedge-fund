-- How often reading a filing failed, so that new filings are read before known bad ones.
ALTER TABLE sec_filings ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0;
UPDATE sec_filings SET failed_attempts = 1 WHERE last_error IS NOT NULL;
