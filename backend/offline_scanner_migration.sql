CREATE TABLE IF NOT EXISTS public.volunteers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    phone_number TEXT NOT NULL,
    college_email TEXT NOT NULL UNIQUE,
    enrollment_number TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    must_change_password BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT TIMEZONE('utc', NOW())
);

CREATE TABLE IF NOT EXISTS public.check_ins (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id TEXT NOT NULL REFERENCES public.active_events(id) ON DELETE CASCADE,
    registration_id TEXT NOT NULL REFERENCES public.registrations(id) ON DELETE CASCADE,
    volunteer_id UUID REFERENCES public.volunteers(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL CHECK (actor_role IN ('admin', 'volunteer')),
    actor_name TEXT NOT NULL,
    scanned_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT TIMEZONE('utc', NOW()),
    CONSTRAINT check_ins_event_registration_unique UNIQUE (event_id, registration_id)
);

CREATE INDEX IF NOT EXISTS idx_check_ins_event_scanned_at
    ON public.check_ins (event_id, scanned_at DESC);

ALTER TABLE public.volunteers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.check_ins ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.volunteers FROM anon, authenticated;
REVOKE ALL ON public.check_ins FROM anon, authenticated;
GRANT ALL ON public.volunteers TO service_role;
GRANT ALL ON public.check_ins TO service_role;

CREATE OR REPLACE FUNCTION public.record_offline_check_in(
    p_event_id TEXT,
    p_registration_id TEXT,
    p_volunteer_id UUID,
    p_actor_role TEXT,
    p_actor_name TEXT,
    p_scanned_at TIMESTAMPTZ
)
RETURNS TABLE (
    id UUID,
    scanned_at TIMESTAMPTZ,
    volunteer_id UUID,
    actor_name TEXT,
    already_checked_in BOOLEAN
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    current_check_in public.check_ins%ROWTYPE;
    did_exist BOOLEAN := FALSE;
BEGIN
    IF p_actor_role NOT IN ('admin', 'volunteer') THEN
        RAISE EXCEPTION 'Invalid scanner role';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM public.registrations r
        WHERE r.id = p_registration_id
          AND r.event_id = p_event_id
          AND LOWER(COALESCE(r.status, '')) = 'confirmed'
    ) THEN
        RAISE EXCEPTION 'Registration is not confirmed for this event';
    END IF;

    IF p_actor_role = 'volunteer' AND NOT EXISTS (
        SELECT 1
        FROM public.volunteers v
        WHERE v.id = p_volunteer_id
          AND v.is_active = TRUE
    ) THEN
        RAISE EXCEPTION 'Volunteer account is inactive';
    END IF;

    INSERT INTO public.check_ins (
        event_id,
        registration_id,
        volunteer_id,
        actor_role,
        actor_name,
        scanned_at
    )
    VALUES (
        p_event_id,
        p_registration_id,
        p_volunteer_id,
        p_actor_role,
        p_actor_name,
        p_scanned_at
    )
    ON CONFLICT (event_id, registration_id) DO NOTHING
    RETURNING * INTO current_check_in;

    IF NOT FOUND THEN
        did_exist := TRUE;
        SELECT *
        INTO current_check_in
        FROM public.check_ins ci
        WHERE ci.event_id = p_event_id
          AND ci.registration_id = p_registration_id
        FOR UPDATE;

        IF p_scanned_at < current_check_in.scanned_at THEN
            UPDATE public.check_ins ci
            SET scanned_at = p_scanned_at,
                volunteer_id = p_volunteer_id,
                actor_role = p_actor_role,
                actor_name = p_actor_name
            WHERE ci.id = current_check_in.id
            RETURNING * INTO current_check_in;
        END IF;
    END IF;

    UPDATE public.registrations r
    SET checked_in = TRUE,
        checked_in_at = current_check_in.scanned_at
    WHERE r.id = p_registration_id
      AND r.event_id = p_event_id;

    RETURN QUERY
    SELECT
        current_check_in.id,
        current_check_in.scanned_at,
        current_check_in.volunteer_id,
        current_check_in.actor_name,
        did_exist;
END;
$$;

REVOKE ALL ON FUNCTION public.record_offline_check_in(TEXT, TEXT, UUID, TEXT, TEXT, TIMESTAMPTZ)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_offline_check_in(TEXT, TEXT, UUID, TEXT, TEXT, TIMESTAMPTZ)
    TO service_role;

NOTIFY pgrst, 'reload schema';
