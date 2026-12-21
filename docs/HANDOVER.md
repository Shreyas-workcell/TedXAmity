# TEDx Amity handover

Updated 21 December 2026. The faculty demo is a private Vercel deployment of the FCFS registration branch. The next development task is the registration form, followed by payment gateway integration.

## Repository and access

- Repository: [Shreyas-workcell/TedXAmity](https://github.com/Shreyas-workcell/TedXAmity), branch `codex/fcfs-private-demo`, [PR #5](https://github.com/Shreyas-workcell/TedXAmity/pull/5).
- Vercel project: [tedx-amity-private-demo](https://vercel.com/shreyas-raichur-s-projects/tedx-amity-private-demo).
- Stable URL: [private demo](https://tedx-amity-private-demo.vercel.app/). Keep Vercel Deployment Protection and the server-side demo password gate enabled. Demo username is `demo`; obtain the password from the project owner.
- Keep Stripe checkout disabled; leave `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` unset until payment integration is ready.

## Database migration and deployment

The owner authorized using the real Supabase project `TedX_Amity` (`qbcpuhdawcngejdbrcqp`) for the private deployment. Both `backend/fcfs_reservations_migration.sql` and `backend/ceremony_migration.sql` were applied successfully on 21 December 2026 (Supabase migration versions `20261221150746` and `20261221150756`). Existing registration, volunteer, session and event data was verified by comparing counts and row-content checksums before and after the migration. All matched: two events, seven registrations, three volunteers, zero event sessions. The new queue and ceremony tables were empty; all 14 queue functions were inaccessible to the anonymous role. Do not rerun these migrations against this database. Do not run `backend/demo_seed.sql` here.

Vercel Production now uses the real project URL and its server-side service-role key; Preview retains the isolated demo project URL and key. The stable URL resolves to the [Ready production deployment](https://vercel.com/shreyas-raichur-s-projects/tedx-amity-private-demo/2THvtrQKsssSJ4ahUikGRDmc3KfX) created 21 December 2026. Signed-out homepage and API requests redirect to Vercel Authentication, and the server returns HTTP 401 without the shared password. The locally saved demo password is outdated, so an authenticated read-only homepage and API check is still pending. No live registration or check-in was created during the migration.

## Registration form handoff

The current branch implements transactional first-come-first-served reservations, queue status and recovery, and a Stripe test-mode checkout path. For the next form changes, preserve the registration endpoint contract, the reservation-token and idempotency headers, and the status polling flow. The backend confirms free registrations atomically and generates a UID and ticket token; paid registration confirmation requires verified payment. Preserve volunteer authentication, QR check-in, and the existing registration fields. Use synthetic records on the isolated demo database for write tests so no real seats are consumed and no real participants are emailed.

See `backend/reservations.py`, `backend/server.py`, and [implementation details](IMPLEMENTATION.md). For deployment settings see [Vercel configuration](VERCEL_DEMO.md). Admin → Section Control controls the ceremony reveal plan and supports manual visibility and scheduled reveals; ceremony mode is off by default. Resend delivery needs separate configuration and verification before using it with real participants. The current demo email sender deliberately restricts delivery to the isolated database.

Keep credentials in Vercel environment settings or ignored local environment files. Never add credentials to commits.
