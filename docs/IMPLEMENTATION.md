# FCFS registration implementation

## Inspected architecture and affected files

The existing React 19/CRACO application uses FastAPI and Supabase PostgreSQL. `frontend/src/pages/RegisterForm.js` posted directly to `backend/server.py:submit_registration`; paid events accepted a receipt URL and inserted a pending registration with a ticket. There was no integrated verified payment gateway. Per-process asyncio locks and insert-then-delete capacity checks were not safe across instances. SQL files applied manually in Supabase are the existing migration system. `module2_ticketing` is a separate downstream ticket delivery/check-in application, not a payment gateway.

Changes are confined to public registration, its database enforcement, payment integration, deployment protection/configuration, tests and documentation. Admin UI and routes remain as before; database capacity constraints also protect their writes. Public UID ticket lookup now requires existing admin authentication; participants recover their own tickets with a reservation token.

- `backend/fcfs_reservations_migration.sql`: persistent queue, RPCs, constraints and triggers.
- `backend/reservations.py`: validation, token authentication, Stripe test Checkout, reconciliation and signed webhooks.
- `backend/server.py`: mounts reservation router, accurate public availability, protected ticket lookup and CRA static serving.
- `backend/demo_access.py`: shared-password gate for the whole demo.
- `frontend/src/hooks/useReservation.js`, `frontend/src/components/ReservationStatus.js`, registration pages: waiting, recovery, countdown, payment and confirmation.
- Root `requirements.txt`, `pyproject.toml`, `vercel.json`: same-origin FastAPI/CRA deployment.

## State machine and concurrency

`WAITING → ALLOCATED → PAYMENT_PENDING → CONFIRMED`. Free registrations confirm atomically when allocated. Waiting or allocated registrations can cancel or expire. A pending payment expires only after Stripe proves the Checkout session is expired/unpaid. Card declines leave Checkout open for a safe retry; they do not release a seat while the customer could still pay. Browser cancel redirects are informational; explicit cancellation expires Checkout authoritatively.

Every allocation transaction locks the event row with `FOR UPDATE`. FIFO sequence numbers are assigned after acquiring that lock, defining backend acceptance order. Availability includes all legacy registrations and all allocated/pending holds, including overdue payments not yet resolved. Triggers prevent capacity reductions and legacy writes from exceeding capacity. One event/email can have only one active reservation. The idempotency key and hashed browser capability token protect retries and ownership. RPC execution is limited to Supabase's backend service role. No in-memory allocator or frontend release timer is used.

Reservation and queue TTLs and occupancy stages live on `active_events`. Stages are explanatory, not invented wait estimates or deliberate delays. Queue status polls automatically advance the queue. An optional scheduled reconciliation endpoint continues cleanup while browsers are closed; configure the included GitHub workflow secrets. GitHub schedules are best effort, so payment webhooks and request-time reconciliation also advance the queue.

## Payment guarantees and limits

Stripe is sandbox-only: the server rejects non-test keys and live payment objects. Prices are captured from the event on the server in integer minor units. Only synchronous card Checkout is enabled. A deterministic Stripe idempotency key prevents duplicate sessions after network failures. Current Stripe status, reservation identity, amount, currency and mode are checked before confirmation. Database confirmation is idempotent, so duplicate and delayed notifications cannot create a second registration. Tickets are returned only after confirmed status; QR images are generated in the authenticated response rather than stored in a public bucket.

Checkout uses Stripe's default provider expiry (24 hours); the configured database payment window is enforced by authenticated polling/reconciliation actively expiring open sessions. A scheduler is required for prompt cleanup without visitors. During a provider outage, safety takes precedence: the seat remains reserved until authoritative verification succeeds. If session creation succeeds but its response and every webhook are lost for over 23 hours, automatic creation retries stop before Stripe's idempotency key can expire. Operator reconciliation is then required; an unconditional finite release cannot be promised during an unresolved payment incident. This limitation is explicit, not an implemented admin feature.

No external Stripe payment or webhook delivery has been claimed as tested without sandbox credentials. No production database migration is performed automatically. Existing pending receipt registrations remain capacity claims and need organizer reconciliation before production adoption. Session capacity enforcement beyond the event-level capacity is not added here. The separate module2 ticketing service is not part of the private demo deployment and must not be separately exposed with demo data.

## Migration and rollback

Apply existing SQL in order (`supabase_setup.sql`, `supabase_updates.sql`, `supabase_registration_migration.sql`, and existing optional migrations needed for other features), then `fcfs_reservations_migration.sql` to an isolated database. The migration rejects existing overbooking instead of deleting data. It removes anonymous registration write access. Retain a database snapshot before any later production migration. Application rollback alone is insufficient because the old direct-registration flow no longer has compatible public write permissions; for this temporary demo, remove the deployment and discard only the isolated demo database after review.

See `VERCEL_DEMO.md` for deployment instructions and `ADMIN_PENDING.md` for deferred work. Test outcomes and actual deployment state must be recorded after verification.

## Verification — 16 December 2026

- Production CRA build: passed.
- Backend API/payment/access tests: 61 passed (Stripe calls mocked, no live payments).
- Real PostgreSQL integration tests: 4 passed, including 12 simultaneous independent database sessions competing for one seat, FIFO release, duplicate identity/idempotency, pending-payment timeout safety, repeated payment confirmation, free confirmation and capacity reduction rejection.
- Frontend recovery/queue tests: 7 passed.
- Browser end-to-end and deployed payment verification remain pending; paid checkout is disabled for the initial demonstration by leaving Stripe keys unset.
- Vercel account observed as Hobby. Actual deployment is pending separate demo Supabase setup and environment configuration.

Run API checks with `.venv/bin/python -m pytest tests/test_reservations_api.py tests/test_demo_access.py -q`. Run database checks with `FCFS_TEST_DSN` pointing at an empty disposable PostgreSQL database, using `tests/test_fcfs_database.py`; tests create schema and synthetic records, never point them at production. Frontend checks: `CI=true npm test -- --watchAll=false --runInBand` in `frontend`.
