-- Add record_consent to phone_users.
-- NULL = not yet asked, TRUE = user consented, FALSE = user declined.
-- Run once on staging and prod.
ALTER TABLE phone_users
    ADD COLUMN IF NOT EXISTS record_consent BOOLEAN DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS record_consent_at TIMESTAMPTZ DEFAULT NULL;
