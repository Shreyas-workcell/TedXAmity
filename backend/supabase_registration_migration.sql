-- Migration: Upgrade registrations table for Amity & External participants, UID, and QR tickets
-- Run this SQL in your Supabase SQL Editor

-- 1. Allow Amity-specific fields to be NULL for External participants
ALTER TABLE registrations
    ALTER COLUMN enrollment_number DROP NOT NULL,
    ALTER COLUMN dob DROP NOT NULL,
    ALTER COLUMN course DROP NOT NULL,
    ALTER COLUMN school DROP NOT NULL;

-- 2. Add category, organization, UID, QR ticket, and fee columns
ALTER TABLE registrations
    ADD COLUMN IF NOT EXISTS participant_category TEXT NOT NULL DEFAULT 'amity',
    ADD COLUMN IF NOT EXISTS organization TEXT,
    ADD COLUMN IF NOT EXISTS uid TEXT,
    ADD COLUMN IF NOT EXISTS ticket_token TEXT,
    ADD COLUMN IF NOT EXISTS qr_ticket_url TEXT,
    ADD COLUMN IF NOT EXISTS qr_ticket_path TEXT,
    ADD COLUMN IF NOT EXISTS payable_amount TEXT;

-- 3. Enforce database-level uniqueness for UID and ticket verification token
ALTER TABLE registrations
    DROP CONSTRAINT IF EXISTS registrations_uid_unique,
    ADD CONSTRAINT registrations_uid_unique UNIQUE (uid);

ALTER TABLE registrations
    DROP CONSTRAINT IF EXISTS registrations_ticket_token_unique,
    ADD CONSTRAINT registrations_ticket_token_unique UNIQUE (ticket_token);

-- 4. Index for faster duplicate email checks per event and UID lookups
CREATE INDEX IF NOT EXISTS idx_registrations_event_email ON registrations (event_id, lower(email));
CREATE INDEX IF NOT EXISTS idx_registrations_uid ON registrations (uid);
