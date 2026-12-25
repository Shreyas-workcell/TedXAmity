-- Migration: Registration Experience Enhancements (event_config JSONB)
-- Branch: feature/registration-experience-enhancements
-- IMPORTANT: DO NOT execute automatically against production (TedX_Amity).
-- Review and apply manually on staging (tedx-amity-private-demo) first,
-- then production only after full verification and team approval.
--
-- Migration application order:
--   1. backend/supabase_setup.sql
--   2. backend/supabase_updates.sql
--   3. backend/supabase_registration_migration.sql
--   4. backend/fcfs_reservations_migration.sql
--   5. backend/offline_scanner_migration.sql (if using volunteer scanner)
--   6. backend/registration_redesign_migration.sql
--   7. backend/registration_experience_migration.sql  <-- THIS FILE
--
-- Backward compatibility:
--   Adds a single nullable-safe JSONB column with default '{}'::jsonb.
--   Existing events, registrations, reservations, queue functions, triggers,
--   and permissions remain 100% intact and continue working unchanged.

BEGIN;

ALTER TABLE public.active_events
  ADD COLUMN IF NOT EXISTS event_config JSONB NOT NULL DEFAULT '{}'::jsonb;

COMMIT;

-- ============================================================
-- ROLLBACK INSTRUCTIONS (Run ONLY if reverting this migration)
-- ============================================================
-- BEGIN;
-- ALTER TABLE public.active_events
--   DROP COLUMN IF EXISTS event_config;
-- COMMIT;
--
-- Note: Dropping event_config only removes custom UI/theme/benefits/form
-- settings. It does NOT affect active_events core columns, registrations,
-- seat_reservations, UIDs, QR tickets, or Stripe payments.
