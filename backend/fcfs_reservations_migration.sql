-- Apply AFTER supabase_updates.sql and supabase_registration_migration.sql.
-- Run once as the database owner, against the isolated demo database first.
BEGIN;

ALTER TABLE public.active_events
  ADD COLUMN reservation_seconds integer NOT NULL DEFAULT 600 CHECK (reservation_seconds BETWEEN 60 AND 3600),
  ADD COLUMN payment_window_seconds integer NOT NULL DEFAULT 1800 CHECK (payment_window_seconds BETWEEN 1800 AND 82800),
  ADD COLUMN queue_wait_seconds integer NOT NULL DEFAULT 1800 CHECK (queue_wait_seconds BETWEEN 60 AND 86400),
  ADD COLUMN occupancy_stages jsonb NOT NULL DEFAULT '[{"below":0.5,"label":"Seats available"},{"below":0.75,"label":"Demand is increasing"},{"below":0.9,"label":"Limited seats remain"},{"below":1,"label":"High demand"},{"below":2,"label":"Waiting for a reservation to resolve"}]';

-- Existing registrations, including legacy pending receipts, remain seat claims.
-- Resolve any existing overbooking deliberately; this migration never deletes data.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.active_events e WHERE e.total_seats <
      (SELECT count(*) FROM public.registrations r WHERE r.event_id=e.id)) THEN
    RAISE EXCEPTION 'Existing registrations exceed capacity; reconcile before migration';
  END IF;
END $$;

CREATE TABLE public.seat_reservations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id text NOT NULL REFERENCES public.active_events(id) ON DELETE CASCADE,
  sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  token_hash text NOT NULL CHECK (token_hash ~ '^[a-f0-9]{64}$'),
  idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 16 AND 128),
  email text NOT NULL,
  participant jsonb NOT NULL,
  state text NOT NULL DEFAULT 'WAITING' CHECK (state IN
    ('WAITING','ALLOCATED','PAYMENT_PENDING','CONFIRMED','PAYMENT_FAILED','CANCELLED','EXPIRED','RELEASED')),
  amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
  currency text NOT NULL DEFAULT 'inr' CHECK (currency = 'inr'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at timestamptz,
  wait_expires_at timestamptz NOT NULL,
  payment_started_at timestamptz,
  payment_session_id text UNIQUE,
  payment_reference text UNIQUE,
  registration_id text UNIQUE,
  UNIQUE(event_id,idempotency_key),
  CHECK (state NOT IN ('ALLOCATED','PAYMENT_PENDING') OR expires_at IS NOT NULL)
);
CREATE UNIQUE INDEX seat_reservations_active_email ON public.seat_reservations(event_id,email)
  WHERE state IN ('WAITING','ALLOCATED','PAYMENT_PENDING','CONFIRMED');
CREATE INDEX seat_reservations_fifo ON public.seat_reservations(event_id,sequence) WHERE state='WAITING';
CREATE INDEX seat_reservations_pending ON public.seat_reservations(expires_at) WHERE state='PAYMENT_PENDING';
ALTER TABLE public.seat_reservations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.seat_reservations FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.seat_reservations TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.seat_reservations_sequence_seq TO service_role;
DROP POLICY IF EXISTS "Anyone can register" ON public.registrations;
REVOKE INSERT, UPDATE, DELETE ON public.registrations FROM anon, authenticated;

-- Includes overdue PAYMENT_PENDING holds: the provider must prove they cannot pay
-- before they can be released. Never expire these based only on a wall clock.
CREATE FUNCTION public.queue_used(p_event_id text) RETURNS bigint
LANGUAGE sql VOLATILE SET search_path=public,pg_temp AS $$
 SELECT (SELECT count(*) FROM registrations WHERE event_id=p_event_id) +
        (SELECT count(*) FROM seat_reservations WHERE event_id=p_event_id AND state IN ('ALLOCATED','PAYMENT_PENDING'));
$$;

CREATE FUNCTION public.queue_guard_capacity() RETURNS trigger
LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE eid text; capacity integer;
BEGIN
  IF TG_TABLE_NAME='active_events' THEN
    IF NEW.total_seats < queue_used(NEW.id) THEN RAISE EXCEPTION 'capacity_below_claims'; END IF;
    RETURN NEW;
  END IF;
  eid := NEW.event_id;
  SELECT total_seats INTO capacity FROM active_events WHERE id=eid FOR UPDATE;
  IF queue_used(eid) > capacity THEN RAISE EXCEPTION 'capacity_exceeded'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER queue_capacity_event BEFORE UPDATE OF total_seats ON public.active_events
  FOR EACH ROW EXECUTE FUNCTION public.queue_guard_capacity();
CREATE TRIGGER queue_capacity_registration AFTER INSERT OR UPDATE ON public.registrations
  FOR EACH ROW EXECUTE FUNCTION public.queue_guard_capacity();
CREATE TRIGGER queue_capacity_reservation AFTER INSERT OR UPDATE ON public.seat_reservations
  FOR EACH ROW EXECUTE FUNCTION public.queue_guard_capacity();

CREATE FUNCTION public.queue_guard_registration() RETURNS trigger
LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
BEGIN
  -- Existing duplicate rows must remain editable for check-in and other updates.
  IF TG_OP='UPDATE' AND NEW.event_id IS NOT DISTINCT FROM OLD.event_id
      AND lower(NEW.email) IS NOT DISTINCT FROM lower(OLD.email) THEN
    RETURN NEW;
  END IF;
  PERFORM 1 FROM active_events WHERE id=NEW.event_id FOR UPDATE;
  IF EXISTS (SELECT 1 FROM registrations WHERE event_id=NEW.event_id
      AND lower(email)=lower(NEW.email) AND id<>NEW.id) THEN
    RAISE EXCEPTION 'duplicate_registration';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER queue_registration_identity BEFORE INSERT OR UPDATE OF event_id, email ON public.registrations
  FOR EACH ROW EXECUTE FUNCTION public.queue_guard_registration();

CREATE FUNCTION public.queue_guard_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
BEGIN
  PERFORM 1 FROM active_events WHERE id=NEW.event_id FOR UPDATE;
  IF NEW.event_id<>OLD.event_id OR NEW.email<>OLD.email OR NEW.token_hash<>OLD.token_hash
      OR NEW.amount_minor<>OLD.amount_minor OR NEW.idempotency_key<>OLD.idempotency_key THEN
    RAISE EXCEPTION 'immutable_reservation';
  END IF;
  IF NEW.state<>OLD.state AND NOT (
    (OLD.state='WAITING' AND NEW.state IN ('ALLOCATED','CANCELLED','EXPIRED')) OR
    (OLD.state='ALLOCATED' AND NEW.state IN ('PAYMENT_PENDING','CONFIRMED','CANCELLED','EXPIRED')) OR
    (OLD.state='PAYMENT_PENDING' AND NEW.state IN ('CONFIRMED','EXPIRED','PAYMENT_FAILED'))
  ) THEN RAISE EXCEPTION 'invalid_reservation_transition'; END IF;
  IF OLD.payment_session_id IS NOT NULL AND NEW.payment_session_id IS DISTINCT FROM OLD.payment_session_id THEN
    RAISE EXCEPTION 'immutable_payment_session';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER queue_transition BEFORE UPDATE ON public.seat_reservations
  FOR EACH ROW EXECUTE FUNCTION public.queue_guard_transition();

CREATE FUNCTION public.queue_confirm(p_id uuid, p_reference text DEFAULT NULL) RETURNS void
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
  INSERT INTO registrations(id,event_id,name,email,contact_number,participant_category,
    enrollment_number,dob,course,school,organization,selected_sessions,payment_receipt_url,
    status,uid,ticket_token,payable_amount)
  VALUES(rid,r.event_id,r.participant->>'name',r.email,r.participant->>'contact_number',
    r.participant->>'participant_category',r.participant->>'enrollment_number',r.participant->>'dob',
    r.participant->>'course',r.participant->>'school',r.participant->>'organization',selected,
    r.participant->>'payment_receipt_url','confirmed','TEDX-'||upper(replace(gen_random_uuid()::text,'-','')),
    replace(gen_random_uuid()::text,'-','')||replace(gen_random_uuid()::text,'-',''),
    CASE WHEN r.amount_minor=0 THEN 'Free' ELSE (r.amount_minor/100.0)::text END);
  -- Session selection is preserved; serialize its counters in a stable order.
  FOREACH sid IN ARRAY selected LOOP
    UPDATE event_sessions SET seats_filled=coalesce(seats_filled,0)+1 WHERE id=sid AND event_id=r.event_id;
  END LOOP;
END $$;

CREATE FUNCTION public.queue_sweep(p_event_id text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE e active_events; r seat_reservations; available bigint;
BEGIN
  SELECT * INTO STRICT e FROM active_events WHERE id=p_event_id FOR UPDATE;
  UPDATE seat_reservations SET state='EXPIRED' WHERE event_id=p_event_id AND
    ((state='ALLOCATED' AND expires_at<=clock_timestamp()) OR
     (state='WAITING' AND wait_expires_at<=clock_timestamp()));
  IF NOT e.is_active OR (nullif(e.registration_closes,'') IS NOT NULL AND e.registration_closes::timestamptz<=clock_timestamp()) THEN
    UPDATE seat_reservations SET state='CANCELLED' WHERE event_id=p_event_id AND state='WAITING';
    RETURN;
  END IF;
  available := e.total_seats-queue_used(p_event_id);
  FOR r IN SELECT * FROM seat_reservations WHERE event_id=p_event_id AND state='WAITING' ORDER BY sequence LIMIT greatest(available,0)
  LOOP
    UPDATE seat_reservations SET state='ALLOCATED',expires_at=clock_timestamp()+make_interval(secs=>e.reservation_seconds) WHERE id=r.id;
    IF r.amount_minor=0 THEN PERFORM queue_confirm(r.id); END IF;
  END LOOP;
END $$;

CREATE FUNCTION public.queue_result(p_id uuid) RETURNS jsonb
LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE r seat_reservations; e active_events; occupied bigint;
BEGIN
  SELECT * INTO STRICT r FROM seat_reservations WHERE id=p_id;
  SELECT * INTO STRICT e FROM active_events WHERE id=r.event_id;
  occupied := queue_used(r.event_id);
  RETURN (to_jsonb(r)-'token_hash'-'idempotency_key') || jsonb_build_object(
    'queue_position',CASE WHEN r.state='WAITING' THEN (SELECT count(*) FROM seat_reservations WHERE event_id=r.event_id AND state='WAITING' AND sequence<=r.sequence) ELSE NULL END,
    'occupancy',CASE WHEN e.total_seats>0 THEN occupied::numeric/e.total_seats ELSE 1 END,
    'occupancy_stages',e.occupancy_stages,'server_time',clock_timestamp(),
    'sold_out',(SELECT count(*) FROM registrations WHERE event_id=r.event_id)>=e.total_seats);
END $$;

CREATE FUNCTION public.queue_join(p_event_id text,p_token_hash text,p_idempotency_key text,p_participant jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE e active_events; r seat_reservations; price text; amount bigint; email_value text;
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
    price := regexp_replace(trim(coalesce(e.fee_amount,'')), '^(₹|INR|Rs\.?)[[:space:]]*', '', 'i');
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

CREATE FUNCTION public.queue_authorize(p_id uuid,p_token_hash text) RETURNS text
LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE eid text;
BEGIN
  SELECT event_id INTO eid FROM seat_reservations WHERE id=p_id AND token_hash=p_token_hash;
  IF eid IS NULL THEN RAISE EXCEPTION 'reservation_not_found'; END IF;
  PERFORM 1 FROM active_events WHERE id=eid FOR UPDATE;
  RETURN eid;
END $$;

CREATE FUNCTION public.queue_status(p_id uuid,p_token_hash text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
BEGIN
  PERFORM queue_sweep(queue_authorize(p_id,p_token_hash));
  RETURN queue_result(p_id);
END $$;

CREATE FUNCTION public.queue_cancel(p_id uuid,p_token_hash text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE eid text;
BEGIN
  eid := queue_authorize(p_id,p_token_hash);
  UPDATE seat_reservations SET state='CANCELLED' WHERE id=p_id AND state IN ('WAITING','ALLOCATED');
  -- A pending payment must be expired at the provider first, even on browser cancellation.
  PERFORM queue_sweep(eid);
  RETURN queue_result(p_id);
END $$;

CREATE FUNCTION public.queue_start_payment(p_id uuid,p_token_hash text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE eid text; r seat_reservations; seconds integer;
BEGIN
  eid := queue_authorize(p_id,p_token_hash);
  PERFORM queue_sweep(eid);
  SELECT * INTO STRICT r FROM seat_reservations WHERE id=p_id;
  IF r.state='PAYMENT_PENDING' THEN RETURN queue_result(p_id); END IF;
  IF r.state<>'ALLOCATED' OR r.amount_minor=0 THEN RAISE EXCEPTION 'not_allocated'; END IF;
  SELECT payment_window_seconds INTO seconds FROM active_events WHERE id=eid;
  UPDATE seat_reservations SET state='PAYMENT_PENDING',payment_started_at=clock_timestamp(),
    expires_at=clock_timestamp()+make_interval(secs=>seconds) WHERE id=p_id;
  RETURN queue_result(p_id);
END $$;

CREATE FUNCTION public.queue_attach_payment(p_id uuid,p_session_id text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE r seat_reservations;
BEGIN
  SELECT * INTO STRICT r FROM seat_reservations WHERE id=p_id;
  PERFORM 1 FROM active_events WHERE id=r.event_id FOR UPDATE;
  SELECT * INTO STRICT r FROM seat_reservations WHERE id=p_id;
  IF r.state NOT IN ('PAYMENT_PENDING','CONFIRMED','EXPIRED') THEN RAISE EXCEPTION 'not_payment_pending'; END IF;
  IF p_session_id IS NULL OR p_session_id='' THEN RAISE EXCEPTION 'session_required'; END IF;
  IF r.payment_session_id IS NOT NULL AND r.payment_session_id<>p_session_id THEN RAISE EXCEPTION 'session_conflict'; END IF;
  UPDATE seat_reservations SET payment_session_id=p_session_id WHERE id=p_id;
  RETURN queue_result(p_id);
END $$;

CREATE FUNCTION public.queue_resolve_payment(p_id uuid,p_session_id text,p_outcome text,p_payment_reference text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE r seat_reservations;
BEGIN
  PERFORM queue_attach_payment(p_id,p_session_id);
  SELECT * INTO STRICT r FROM seat_reservations WHERE id=p_id;
  IF r.state='PAYMENT_PENDING' THEN
    IF p_outcome='paid' THEN
      IF nullif(p_payment_reference,'') IS NULL THEN RAISE EXCEPTION 'payment_reference_required'; END IF;
      PERFORM queue_confirm(p_id,p_payment_reference);
    ELSIF p_outcome='expired' THEN
      UPDATE seat_reservations SET state='EXPIRED' WHERE id=p_id;
    ELSE RAISE EXCEPTION 'invalid_payment_outcome'; END IF;
  ELSIF (r.state='CONFIRMED' AND p_outcome<>'paid') OR (r.state='EXPIRED' AND p_outcome<>'expired') THEN
    RAISE EXCEPTION 'contradictory_payment_outcome';
  END IF;
  PERFORM queue_sweep(r.event_id);
  RETURN queue_result(p_id);
END $$;

-- Restrict every helper as well as RPC entrypoints: SECURITY DEFINER does not
-- make a function private. Only the trusted backend service role may execute.
DO $$ DECLARE f record; BEGIN
  FOR f IN SELECT p.oid::regprocedure AS signature FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname='public' AND p.proname LIKE 'queue_%'
  LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated', f.signature);
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role', f.signature);
  END LOOP;
END $$;
COMMIT;
