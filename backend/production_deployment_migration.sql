-- ============================================================================
-- TEDx Amity MAIN PRODUCTION Deployment Migration
-- Target Supabase Project: TedX_Amity (MAIN PRODUCTION)
-- Combined from:
--   1. backend/registration_redesign_migration.sql (PR #6)
--   2. backend/registration_experience_migration.sql (feature/registration-experience-enhancements)
--
-- IMPORTANT SAFETY RULES:
--   - DO NOT execute automatically. Review carefully and run manually in the
--     Supabase SQL Editor for TedX_Amity ONLY after staging verification.
--   - Idempotent and non-destructive: preserves ALL existing events,
--     registrations, seat_reservations, UIDs, QR tickets, attendance, and
--     payment records. Never drops/recreates tables or resets sequences.
--   - Prerequisites already present in TedX_Amity:
--       * 20261221150746 fcfs_reservations
--       * 20261221150756 ceremony_visibility
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- STEP 1: Independent category pricing on public.active_events (PR #6)
-- Backfills from legacy fee_amount ONLY when each column is first created so
-- rerunning this script never overwrites independently configured prices.
-- Free events (is_paid = false) keep their payment behaviour unchanged.
-- ----------------------------------------------------------------------------
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'active_events' AND column_name = 'amity_fee_amount'
  ) THEN
    ALTER TABLE public.active_events
      ADD COLUMN amity_fee_amount TEXT NOT NULL DEFAULT '499';
    UPDATE public.active_events
      SET amity_fee_amount = trim(fee_amount)
      WHERE is_paid = true AND nullif(trim(fee_amount), '') IS NOT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'active_events' AND column_name = 'external_fee_amount'
  ) THEN
    ALTER TABLE public.active_events
      ADD COLUMN external_fee_amount TEXT NOT NULL DEFAULT '499';
    UPDATE public.active_events
      SET external_fee_amount = trim(fee_amount)
      WHERE is_paid = true AND nullif(trim(fee_amount), '') IS NOT NULL;
  END IF;
END $$;

-- ----------------------------------------------------------------------------
-- STEP 2: Event configuration JSONB on public.active_events
--         (feature/registration-experience-enhancements)
-- Stores public visibility, registration open/close, category toggles,
-- benefits, ticket theme, waiting screen settings, and form field labels.
-- Existing rows receive '{}'::jsonb and fall back safely to app defaults.
-- ----------------------------------------------------------------------------
ALTER TABLE public.active_events
  ADD COLUMN IF NOT EXISTS event_config JSONB NOT NULL DEFAULT '{}'::jsonb;

-- ----------------------------------------------------------------------------
-- STEP 3: Privacy-safe Aadhaar metadata columns on public.registrations (PR #6)
-- Raw 12-digit Aadhaar is NEVER stored. Backend computes HMAC-SHA256 using
-- AADHAAR_HASH_PEPPER and passes only aadhaar_last4 and aadhaar_hash.
-- Both columns are nullable so existing registrations remain untouched.
-- ----------------------------------------------------------------------------
ALTER TABLE public.registrations
  ADD COLUMN IF NOT EXISTS aadhaar_last4 TEXT,
  ADD COLUMN IF NOT EXISTS aadhaar_hash TEXT;

-- ----------------------------------------------------------------------------
-- STEP 4: Update public.queue_confirm (PR #6)
-- Identical to fcfs_reservations_migration.sql except persists aadhaar_last4
-- and aadhaar_hash into public.registrations. Preserves signature, UID/token
-- generation, payment verification, and session seat counters.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.queue_confirm(p_id uuid, p_reference text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE r seat_reservations; rid text; sid text; selected text[];
BEGIN
  SELECT * INTO STRICT r FROM seat_reservations WHERE id=p_id;
  IF r.state='CONFIRMED' THEN RETURN; END IF;
  IF r.state NOT IN ('ALLOCATED','PAYMENT_PENDING') THEN RAISE EXCEPTION 'not_reserved'; END IF;
  IF r.amount_minor>0 AND (r.state<>'PAYMENT_PENDING' OR p_reference IS NULL) THEN
    RAISE EXCEPTION 'payment_not_verified';
  END IF;
  rid := gen_random_uuid()::text;
  -- Move the claim first, inside the same transaction, so it is never counted twice.
  UPDATE seat_reservations SET state='CONFIRMED',registration_id=rid,payment_reference=p_reference WHERE id=p_id;
  selected := ARRAY(SELECT jsonb_array_elements_text(coalesce(r.participant->'selected_sessions','[]'::jsonb)));
  INSERT INTO registrations(
    id,event_id,name,email,contact_number,participant_category,
    enrollment_number,dob,course,school,organization,selected_sessions,payment_receipt_url,
    aadhaar_last4,aadhaar_hash,
    status,uid,ticket_token,payable_amount
  )
  VALUES(
    rid,r.event_id,r.participant->>'name',r.email,r.participant->>'contact_number',
    r.participant->>'participant_category',r.participant->>'enrollment_number',r.participant->>'dob',
    r.participant->>'course',r.participant->>'school',r.participant->>'organization',selected,
    r.participant->>'payment_receipt_url',
    r.participant->>'aadhaar_last4',r.participant->>'aadhaar_hash',
    'confirmed','TEDX-'||upper(replace(gen_random_uuid()::text,'-','')),
    replace(gen_random_uuid()::text,'-','')||replace(gen_random_uuid()::text,'-',''),
    CASE WHEN r.amount_minor=0 THEN 'Free' ELSE (r.amount_minor/100.0)::text END
  );
  -- Session selection is preserved; serialize its counters in a stable order.
  FOREACH sid IN ARRAY selected LOOP
    UPDATE event_sessions SET seats_filled=coalesce(seats_filled,0)+1 WHERE id=sid AND event_id=r.event_id;
  END LOOP;
END $$;

-- ----------------------------------------------------------------------------
-- STEP 5: Update public.queue_join (PR #6)
-- Calculates payable amount server-side from external_fee_amount or
-- amity_fee_amount (fallback: legacy fee_amount, then '499'). Uses pure-ASCII
-- chr(8377) for the Unicode Rupee symbol (U+20B9). Preserves FCFS locking,
-- idempotency, duplicate prevention, capacity checks, and SECURITY DEFINER.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.queue_join(p_event_id text,p_token_hash text,p_idempotency_key text,p_participant jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE
  e active_events;
  r seat_reservations;
  raw_price text;
  price text;
  amount bigint;
  email_value text;
  category_value text;
BEGIN
  SELECT * INTO e FROM active_events WHERE id=p_event_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'event_not_found'; END IF;
  SELECT * INTO r FROM seat_reservations WHERE event_id=p_event_id AND idempotency_key=p_idempotency_key;
  IF FOUND THEN
    IF r.token_hash<>p_token_hash OR r.participant<>p_participant THEN RAISE EXCEPTION 'idempotency_conflict'; END IF;
    PERFORM queue_sweep(p_event_id);
    RETURN queue_result(r.id);
  END IF;
  IF NOT e.is_active OR (nullif(e.registration_closes,'') IS NOT NULL AND e.registration_closes::timestamptz<=clock_timestamp()) THEN
    RAISE EXCEPTION 'registration_closed';
  END IF;
  PERFORM queue_sweep(p_event_id);
  email_value := lower(trim(p_participant->>'email'));
  IF email_value IS NULL OR email_value='' THEN RAISE EXCEPTION 'email_required'; END IF;
  IF EXISTS (SELECT 1 FROM registrations WHERE event_id=p_event_id AND lower(email)=email_value) OR
     EXISTS (SELECT 1 FROM seat_reservations WHERE event_id=p_event_id AND email=email_value AND state IN ('WAITING','ALLOCATED','PAYMENT_PENDING','CONFIRMED')) THEN
    RAISE EXCEPTION 'duplicate_registration';
  END IF;
  IF (SELECT count(*) FROM registrations WHERE event_id=p_event_id)>=e.total_seats THEN RAISE EXCEPTION 'sold_out'; END IF;
  amount := 0;
  IF e.is_paid THEN
    category_value := coalesce(nullif(lower(trim(p_participant->>'participant_category')), ''), 'amity');
    IF category_value = 'external' THEN
      raw_price := coalesce(nullif(trim(e.external_fee_amount),''), nullif(trim(e.fee_amount),''), '499');
    ELSIF category_value = 'amity' THEN
      raw_price := coalesce(nullif(trim(e.amity_fee_amount),''), nullif(trim(e.fee_amount),''), '499');
    ELSE
      RAISE EXCEPTION 'invalid_participant_category';
    END IF;
    -- Pure-ASCII regex: chr(8377) is the Unicode Rupee symbol (U+20B9)
    price := regexp_replace(
        raw_price,
        concat('^(', chr(8377), '|INR|Rs[.]?)[[:space:]]*'),
        '',
        'i'
    );
    IF price !~ '^[0-9]+(\.[0-9]{1,2})?$' THEN RAISE EXCEPTION 'invalid_event_price'; END IF;
    amount := (price::numeric*100)::bigint;
    IF amount<=0 THEN RAISE EXCEPTION 'invalid_event_price'; END IF;
  END IF;
  -- The sequence is assigned only AFTER locking the event, defining server acceptance order.
  INSERT INTO seat_reservations(event_id,token_hash,idempotency_key,email,participant,amount_minor,wait_expires_at)
  VALUES(p_event_id,p_token_hash,p_idempotency_key,email_value,p_participant,amount,
    clock_timestamp()+make_interval(secs=>e.queue_wait_seconds)) RETURNING * INTO r;
  PERFORM queue_sweep(p_event_id);
  RETURN queue_result(r.id);
END $$;

-- ----------------------------------------------------------------------------
-- STEP 6: Re-apply least-privilege permissions on replaced functions
-- ----------------------------------------------------------------------------
REVOKE ALL ON FUNCTION public.queue_confirm(uuid, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.queue_confirm(uuid, text) TO service_role;
REVOKE ALL ON FUNCTION public.queue_join(text, text, text, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.queue_join(text, text, text, jsonb) TO service_role;

COMMIT;

-- ============================================================================
-- POST-DEPLOYMENT READ-ONLY VERIFICATION QUERIES (Run manually after COMMIT)
-- ============================================================================
-- SELECT column_name, data_type, column_default, is_nullable
-- FROM information_schema.columns
-- WHERE table_schema = 'public'
--   AND ((table_name = 'active_events' AND column_name IN ('amity_fee_amount', 'external_fee_amount', 'event_config'))
--     OR (table_name = 'registrations' AND column_name IN ('aadhaar_last4', 'aadhaar_hash')))
-- ORDER BY table_name, column_name;
--
-- SELECT routine_name, grantee, privilege_type
-- FROM information_schema.routine_privileges
-- WHERE routine_schema = 'public'
--   AND routine_name IN ('queue_join', 'queue_confirm')
-- ORDER BY routine_name, grantee;

-- ============================================================================
-- ROLLBACK GUIDANCE (Manual only - restore functions from fcfs_reservations_migration.sql)
-- ============================================================================
-- 1. Re-create original queue_confirm and queue_join verbatim from
--    backend/fcfs_reservations_migration.sql using CREATE OR REPLACE FUNCTION,
--    and re-apply REVOKE ALL / GRANT EXECUTE TO service_role.
-- 2. Only if reverting the schema columns completely (data loss for custom
--    event_config / aadhaar metadata):
--    BEGIN;
--    ALTER TABLE public.active_events
--      DROP COLUMN IF EXISTS event_config,
--      DROP COLUMN IF EXISTS amity_fee_amount,
--      DROP COLUMN IF EXISTS external_fee_amount;
--    ALTER TABLE public.registrations
--      DROP COLUMN IF EXISTS aadhaar_last4,
--      DROP COLUMN IF EXISTS aadhaar_hash;
--    COMMIT;
