# TEDx Amity API — Postman Collection

## Files
- `TEDxAmity_API.postman_collection.json` — Complete request collection with automated assertions.
- `TEDxAmity_Local.postman_environment.json` — Environment template using:
  - `base_url` (default: `http://localhost:8000`)
  - `event_id` (default: `tedx-registration-test`)
  - `uid` (auto-populated on confirmed registration)
  - `admin_token` (secret, auto-populated by **Admin Auth Login**)

## How to Import & Run
1. Open **Postman** → **Import**.
2. Import both `TEDxAmity_API.postman_collection.json` and `TEDxAmity_Local.postman_environment.json`.
3. Select the **TEDx Amity Local (Staging)** environment in the top-right dropdown.
4. Start your local backend pointing at **staging** (`tedx-amity-private-demo`, never production).
5. Fill in your local admin credentials in **Admin Auth Login** (do **not** save or commit real passwords).
6. Run individual requests or use **Collection Runner** to execute automated assertions.

## Safety Notes
- Always use synthetic 12-digit Aadhaar values (e.g. `123456789012`).
- Never store real credentials, tokens, or production URLs in these JSON files.
- The **Admin Update Benefits, Ticket Theme & Waiting Screen Config** request returns `503` if `backend/registration_experience_migration.sql` has not yet been applied on staging.
