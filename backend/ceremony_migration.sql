-- Apply to the target Supabase project before enabling ceremony mode.
CREATE TABLE IF NOT EXISTS public.ceremony_visibility (
    section text PRIMARY KEY CHECK (section IN (
        'ceremony', 'about', 'gallery', 'events', 'speakers',
        'registration', 'team', 'sponsors', 'recruitment'
    )),
    mode text NOT NULL CHECK (mode IN ('hidden', 'visible', 'scheduled')),
    reveal_at timestamptz,
    CHECK ((mode = 'scheduled') = (reveal_at IS NOT NULL)),
    CHECK (section <> 'ceremony' OR mode <> 'scheduled')
);

ALTER TABLE public.ceremony_visibility ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.ceremony_visibility FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.ceremony_visibility TO service_role;
