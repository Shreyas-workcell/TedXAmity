# Protected faculty demonstration on Vercel

## Deployment status

The account UI was verified as **Hobby**. The user selected a shared demo password and deferred paid checkout. This guide describes the original isolated faculty demo setup. On 21 December 2026 the project owner authorized connecting the stable private deployment to the real `TedX_Amity` Supabase database. See [the handover](HANDOVER.md) for current migration and deployment status. Keep payment credentials unset and use the isolated database for synthetic write tests.

## Repository compatibility

The website is React 19 with Create React App/CRACO (`frontend/package.json`), backed by FastAPI (`backend/server.py`) and Supabase PostgreSQL/storage. It is not Next.js. The separate `module2_ticketing` project handles ticket delivery and seating; its existing Vercel configuration does not deploy the main website.

Vercel supports both CRA and FastAPI. Use **one same-origin demo project** for the website and `/api` so browser requests carry deployment-protection cookies. A frontend on one protected hostname calling an independently protected API on another hostname needs additional authentication/proxy configuration. Never put a Vercel bypass secret in a `REACT_APP_*` variable.

Recommended native FastAPI packaging (confirm the repository configuration and test a build before deployment):

- Project root: repository root, `.`.
- Framework preset: FastAPI.
- Python entrypoint: `backend.server:app`, declared in root `pyproject.toml` under `[tool.vercel]`.
- Python dependencies: a root `requirements.txt` pointing to the backend runtime dependencies. The original backend requirements contain unrelated AI/data packages; avoid bundling these into the demo function.
- Build: install frontend dependencies using its checked-in lockfile, then run `npm run build --prefix frontend` (CRACO). Declare the command in `[tool.vercel.scripts]` or Vercel Build Command, not both.
- Serve `frontend/build` with a SPA fallback after API routes. `GET /register/...` must return the React entry page; an unknown `/api/...` must remain an API 404.
- Output Directory: leave unset for the FastAPI preset. The CRA build is served by the Python application, not configured as a separate Vercel output directory.
- Set `[tool.vercel.fastapi.static] cdn = false` if application-level demo authentication protects files. This ensures static resources cannot bypass its checks.
- Use relative `/api` requests in production. The current development default of `http://localhost:8000` must not remain in a hosted frontend bundle.

Do not copy an untested deployment recipe into production. If the final repository uses another supported configuration, use that configuration's root/build settings and verify all URLs below.

## Private access: select people, not an obscure URL

Inspect the actual team plan in Vercel Billing, then the project's **Settings → Deployment Protection** before deploying. Record the observed plan and protection settings in the implementation report.

As checked against Vercel's official documentation on 16 December 2026:

| Option | Availability | Suitability |
| --- | --- | --- |
| Vercel Authentication, All Deployments | Included on Hobby, Pro and Enterprise | Recommended: protects production domains, preview domains and generated deployment URLs. |
| Vercel Authentication, Standard Protection | Included on all plans | Leaves production domains public; insufficient for a fully private demo. |
| External authenticated collaborator | Hobby permits one external user per account; Pro supports more | Suitable for one faculty advisor. Viewer signs into Vercel; access can be revoked. |
| Password Protection | Not on Hobby; Pro has a separate $20/month/project charge; included on Enterprise | Shared password can be forwarded; identity-based access is preferable. Do not enable a paid add-on without approval. |
| Shareable bypass link | Available, with a Hobby limit | Anyone holding the link can bypass protection. Do not use this for selected-person access. |

For this demo use the implemented server password gate: `DEMO_MODE=true`, `DEMO_PASSWORD` at least 20 random characters, browser username `demo`. The Vercel configuration forces demo mode. HTML, assets, and APIs require authentication; missing password fails closed. Signed HttpOnly cookies expire after eight hours. Password possession grants viewer access, so distribute it only to intended viewers. Vercel Authentication → All Deployments can additionally be enabled. Do not create domain exceptions. After deployment, authorize only the intended faculty account using the deployment Share/access controls. Sending an invitation email requires the owner's instruction and the faculty email address; alternatively the faculty member can request access and the owner can approve it. No account plan has been inferred from these documentation entitlements.

If the account cannot enable the required protection, keep the deployment unpublished until application-level authentication is present: an explicit viewer allowlist, server-verified login, secure HttpOnly session cookies, expiry/logout, and authorization on every page/API/static response. A client-side password screen, hidden URL, `robots.txt`, or frontend email check does not provide privacy. A shared server-side demo password restricts possession, but is not an identity allowlist.

## Isolated setup

1. Create a separate Supabase **demo** project. Do not copy participant records from production. Apply the existing SQL schema/migrations in their documented order, followed by the reservation migration delivered with this change. Use synthetic participants and a small event capacity, such as two seats.
2. Ensure queue/reservation tables are inaccessible to anonymous Supabase clients. Server-only RPCs must require the service role. Confirm existing public-read policies do not expose participant data or ticket credentials. Use private storage for sensitive payment/ticket artifacts, or authenticated short-lived access.
3. In Vercel, import `Shreyas-workcell/TedXAmity` as a dedicated demo project. Review the root and framework settings above. Configure protection before its first deployment: Vercel's initial deployment may be production.
4. Add isolated environment variables in the Vercel dashboard, using the final checked-in example file as the authoritative variable list. Scope variables to this demo project/environments only. Required existing server variables are `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (or legacy `SUPABASE_SERVICE_KEY`), `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `JWT_SECRET`. Set strong unique admin/JWT values rather than the source defaults. `CORS_ORIGINS` must contain only authorized demo origins if cross-origin calls are needed.
5. `REACT_APP_BACKEND_URL` is public build-time configuration, never a secret. Use the final implementation's same-origin configuration. Disable production source maps for the private demo if desired, but source-map settings are not access control.
6. Configure only the implemented payment provider's **sandbox/test** credentials. A dependency in `requirements.txt` is not evidence that a provider is integrated. The original website takes a static payment link/QR and uploaded receipt; that is not an authoritative payment API. Choose/enable the supported sandbox integration before claiming verified paid registrations.
7. Configure the demo-only payment return/cancel URL and signed webhook endpoint from the backend implementation. A return URL is navigation, not proof of payment. Keep webhook signing secrets and API keys server-side. Do not reuse production endpoints.
8. Deploy the tested revision. Save its commit SHA, project name and deployment URL. Review build/runtime logs without exposing tokens or participant data.

## Webhooks behind deployment protection

A payment provider cannot complete an interactive Vercel login. Keep the website protected and configure a **Protection Bypass for Automation** secret only in the payment provider's server-side webhook configuration. Prefer its `x-vercel-protection-bypass` header when supported. When custom headers are unavailable, Vercel supports the same name as a query parameter on the webhook URL. Treat that complete URL as a secret, omit it from docs/logs, and revoke it after the demonstration. This bypass is project-wide, not limited to the webhook route, so it must never be shared as a viewer link.

The webhook handler must still verify the provider signature and process events idempotently. Deployment bypass is not payment authentication. Do not set a whole domain as an unprotected exception merely to enable webhooks. If using application-level authentication, exempt only the signed webhook endpoint, not a broad API prefix.

Keep return/cancel URLs on the same stable protected demo hostname the participant opened, because the Vercel access cookie is URL-scoped. Test the complete external payment round trip.

## Serverless operation

- Persist queue ordering, reservations and payment state in PostgreSQL. Serialize allocation in database transactions; process memory and Python locks cannot coordinate Vercel instances.
- The Supabase HTTP client can be reused per process; PostgreSQL transactions must run inside server-side RPCs. Do not spread a transaction over separate HTTP calls. If introducing direct PostgreSQL connections, use Supabase's appropriate pooler and bounded connections.
- Keep polling requests short. Never sleep in a function for the indicative occupancy waiting stage. Do not keep a function open for the full reservation countdown.
- Store files in Supabase storage. Function-local disk is not persistent state.
- A scheduled reconciliation endpoint must be authenticated and safe to retry. Run it using a scheduler whose plan/frequency meets the reservation policy, even if all browsers close. Request-triggered cleanup is useful but does not by itself guarantee timely cleanup during inactivity.
- Reconcile payment with the provider before releasing a payment-pending seat. A network failure is an unknown result, not a failed payment. Record unresolved cases and use a bounded payment/order lifecycle; never silently sell an uncertain seat twice.
- Size runtime dependencies to the current Python function bundle limit and keep provider calls within the configured function duration. Verify limits in the actual project rather than relying on long-running background processes.

## Acceptance checks before faculty access

Use synthetic data and sandbox payment methods only. Record actual results; a successful build does not prove these checks.

1. Open every production alias, preview URL, and generated deployment URL in a signed-out browser: it must require authorization. Repeat against `/api`, direct static files and registration status endpoints. Confirm an unauthorized Vercel account is rejected and the intended viewer can enter.
2. Open a deep registration route and refresh. Submit a form, refresh during allocation, disconnect/reconnect, and resume without creating another queue entry.
3. Set capacity to one and submit competing requests from separate clients/processes. Only one reservation can consume capacity; other participants must remain ordered in the queue. Verify the invariant in PostgreSQL, not just the browser.
4. Verify success, decline, cancellation, abandoned checkout, reservation expiry, delayed notification and duplicate webhook scenarios. Check that a browser success redirect cannot confirm a ticket.
5. Close every participant browser. Verify the independent reconciliation mechanism advances or expires reservations correctly. Reopen a waiting participant and confirm recovery.
6. Confirm payment amount/currency/order association, exactly one registration and ticket, and denial of access to another participant's details.
7. Test invalid signatures and a valid sandbox webhook through deployment protection. Verify that webhook retries do not allocate additional seats or duplicate charges.
8. Inspect the built frontend for accidentally embedded service keys, payment secrets, database passwords, Vercel bypass secrets and production hostnames.
9. Verify the website's existing pages, ticket view and admin login still work. Admin queue management remains deferred; see [ADMIN_PENDING.md](ADMIN_PENDING.md).

## Removal and rollback

After review, revoke faculty access and the demo automation bypass secret, disable sandbox webhook delivery and scheduled reconciliation, remove demo deployments/project or disable their access, and remove demo-only provider keys. Delete the isolated Supabase demo data/project when no longer needed. Do not delete production resources. For a code rollback, redeploy the recorded known-good revision; review database migration compatibility separately and never drop production reservation/payment records to roll back UI code.

## Official references

- [Vercel deployment protection](https://vercel.com/docs/deployment-protection)
- [Current protection plan availability and pricing](https://vercel.com/docs/deployment-protection/usage-and-pricing)
- [Vercel Authentication and external access](https://vercel.com/docs/deployment-protection/methods-to-protect-deployments/vercel-authentication)
- [Sharing deployments](https://vercel.com/docs/deployments/sharing-deployments)
- [Automation bypass and webhooks](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/protection-bypass-automation)
- [FastAPI deployment, static files and middleware](https://vercel.com/docs/frameworks/backend/fastapi)
- [Create React App deployment](https://vercel.com/docs/frameworks/frontend/create-react-app)
- [Monorepo projects and root directories](https://vercel.com/docs/monorepos)

## Implemented endpoints and disabled payments

`POST /api/register` accepts the existing participant fields plus `X-Reservation-Token` and `Idempotency-Key`. Status/recovery/cancel routes are documented in `backend/reservations.py`. Stripe Checkout uses `POST /api/reservations/{id}/payment`, signed notifications use `POST /api/payments/stripe/webhook`, and authenticated cleanup is `GET /api/internal/reconcile`. Configure GitHub secrets `DEMO_RECONCILE_URL` and `CRON_SECRET` for the included five-minute best-effort cleanup workflow. The webhook and cleanup routes are exempt from shared-password auth but independently verify signatures/Bearer credentials.

For the currently requested demo, leave `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` unset and seed free events. Paid checkout fails closed with HTTP 503; it never issues a charge or falsely confirms payment. Use `backend/.env.example` for the authoritative server-variable list. The queue and ceremony migrations are already applied to `TedX_Amity`; see the handover. For other environments, apply the migrations before deployment.

Apply `backend/demo_seed.sql` only to the isolated database. It creates a free event for ticket confirmation and a one-seat reservation event for queue/expiry demonstration. The latter cannot complete checkout until Stripe test access is configured. Open it in separate browsers with different synthetic emails: one receives a 60-second hold and the other waits, then automatically advances after the unused hold expires.
