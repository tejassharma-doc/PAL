-- Add preferred_language to phone_users table.
-- Run once on staging and prod.
ALTER TABLE phone_users
    ADD COLUMN IF NOT EXISTS preferred_language VARCHAR(10) DEFAULT 'en';
