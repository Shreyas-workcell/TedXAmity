# TEDx Amity handover

The current task is to get the FCFS registration changes running in a private faculty demo on Vercel. Use the existing Vercel project, keep paid checkout disabled, and preserve the existing website and its Supabase data.

## Where we stopped

- GitHub branch: `codex/fcfs-private-demo`. The branch adds transactional seat allocation, a persistent queue, browser recovery, and Stripe test-mode integration. The FastAPI dependency fix is commit `adfd041`.
- Vercel project: [tedx-amity-private-demo](https://vercel.com/shreyas-raichur-s-projects/tedx-amity-private-demo). The GitHub repository is connected. Vercel built `adfd041` and marked the [preview deployment](https://vercel.com/shreyas-raichur-s-projects/tedx-amity-private-demo/DgpoWJ1RVHANC9CAQPyBUp2ntGtG) ready. The previous stable deployment returned HTTP 500 because FastAPI was missing. The preview has not been promoted.
- Access: signed-out requests to the [preview URL](https://tedx-amity-private-demo-kpg1dtdby-shreyas-raichur-s-projects.vercel.app/) redirect to Vercel Authentication. The connected browser then stopped at the app's authentication challenge, so rendering after password entry still needs verification. The app username is `demo`. Use the password configured in Vercel.
- Database: the user requested reusing the existing `TedX_Amity` Supabase project. A read-only check found two events and seven registrations. The reservation migration has not been applied. Demo fixtures have not been loaded.
- Paid checkout: leave `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` unset in Vercel. There has been no live Stripe verification.

## How to resume

1. Open the preview while signed into Vercel and enter the shared demo password. Verify the homepage and its assets load. If the browser still reports an authentication error, check the Preview environment's `DEMO_PASSWORD` and the deployment runtime logs before rebuilding. Keep Vercel Authentication enabled.
2. Review [the reservation migration](../backend/fcfs_reservations_migration.sql) before applying it to the shared database. It preserves existing registration rows but changes registration write permissions and installs capacity triggers. Check for callers that write directly as `anon` or `authenticated` and take a restorable backup before applying it. The [demo seed](../backend/demo_seed.sql) is for an isolated database and should not be run against the shared project.
3. Once the migration is applied and PostgREST sees the new table and RPCs, verify the registration page, final-seat queue behavior, and browser recovery. Avoid consuming seats in live events during demo testing.
4. Promote the verified preview to the stable demo domain. Recheck the stable URL signed out and signed in. Faculty viewers must pass the project's Vercel Authentication and the app password prompt. Share the password separately from the URL.

The production frontend build passed. Local verification covered 61 backend API and access tests, four PostgreSQL integration tests, and seven frontend tests. See [implementation details](IMPLEMENTATION.md), [Vercel configuration](VERCEL_DEMO.md), and the [deferred admin checklist](ADMIN_PENDING.md). Keep credentials in Vercel environment settings or an ignored local environment file.

## Ceremony reveal controls

Apply `backend/ceremony_migration.sql` to the deployment's database. In Admin → Section Control, enable ceremony mode to start using the saved reveal plan. A fresh plan keeps Home visible and hides every configurable section. Reveal or hide sections individually, or schedule them using the timezone displayed on the admin page. Saving a new action replaces the previous schedule for that section. Public pages check for changes about every four seconds. Turning ceremony mode off shows all sections and preserves the plan.

Resend delivery and the camera check-in test remain pending.
