# Module 2: Automated QR Ticket Emails (Resend + Supabase)

## Setup
1. Run `module2_migration.sql` in the Supabase SQL Editor to add `email_sent`, `email_sent_at`, and `seat_number` to `registrations`.
2. Install Resend in the backend Python environment:
   `pip install resend`
3. Add `RESEND_API_KEY` to `.env` (and optionally `EVENT_TITLE` to override the event title).

## Usage
Run `python module2_ticketing/send_qr_tickets.py` to email dynamic HTML QR passes to all unsent registrations.