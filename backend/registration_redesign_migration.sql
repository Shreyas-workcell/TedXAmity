-- Migration: Separate category pricing and privacy-safe Aadhaar metadata
-- IMPORTANT: DO NOT execute automatically against the live database.
-- Review and run manually in Supabase SQL Editor after approval.
-- Safe and non-destructive: adds columns only; never drops or modifies existing records.

BEGIN;

-- 1. Independent registration pricing per participant category (defaults to INR 499)
-- Backfill runs only when each column is first created, so rerunning this migration
-- never overwrites independently configured Amity / Non-Amity prices.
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

-- 2. Privacy-safe Aadhaar storage on registrations (NO plaintext Aadhaar stored)
ALTER TABLE public.registrations
  ADD COLUMN IF NOT EXISTS aadhaar_last4 TEXT,
  ADD COLUMN IF NOT EXISTS aadhaar_hash TEXT;

-- 3. Update queue_confirm to persist aadhaar_last4 and aadhaar_hash (never plaintext Aadhaar)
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

-- 4. Update queue_join to calculate payable amount from the participant's category price
-- Never trusts any price submitted by the frontend.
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

-- Re-apply least-privilege permissions on updated RPC functions
REVOKE ALL ON FUNCTION public.queue_confirm(uuid, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.queue_confirm(uuid, text) TO service_role;
REVOKE ALL ON FUNCTION public.queue_join(text, text, text, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.queue_join(text, text, text, jsonb) TO service_role;

COMMIT;
