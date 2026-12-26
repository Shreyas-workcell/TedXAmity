"""Persistent reservations and Stripe Checkout; no process-local allocation locks."""
from backend.event_config import normalize_event_config, validate_event_config_update
from backend.demo_ticket_email import send_demo_ticket

import base64
import hashlib
import hmac
import io
import logging
import os
import re
from datetime import datetime, timezone, timedelta
from uuid import UUID

import qrcode
import stripe
from fastapi import APIRouter, Header, HTTPException, Request

log = logging.getLogger(__name__)


def token_hash(token):
    if not token or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', token):
        raise HTTPException(401, 'Reservation access token required.')
    return hashlib.sha256(token.encode()).hexdigest()


def resolve_category_fee(event, category):
    """Return authoritative payable fee string for the given participant category.

    Never trusts any price submitted by the frontend. Defaults to '499' when a
    category-specific price and legacy fee_amount are not configured.
    """
    if not event.get('is_paid'):
        return 'Free'
    cat = (category or 'amity').strip().lower()
    raw = (
        event.get('external_fee_amount')
        if cat == 'external'
        else event.get('amity_fee_amount')
    )
    if raw is None or not str(raw).strip():
        raw = event.get('fee_amount')
    if raw is None or not str(raw).strip():
        return '499'
    return str(raw).strip()


def validate_aadhaar(raw_value):
    """Validate mandatory 12-digit numeric Aadhaar and return privacy-safe metadata.

    Uses HMAC-SHA256 with a required server-side secret pepper (`AADHAAR_HASH_PEPPER`).
    Never silently falls back to unpeppered SHA-256 and never returns raw Aadhaar.
    """
    if not isinstance(raw_value, str):
        raise HTTPException(400, 'Aadhaar number must be exactly 12 digits.')
    value = raw_value.strip()
    if not value:
        raise HTTPException(400, 'Aadhaar number is required.')
    if not re.fullmatch(r'\d{12}', value):
        raise HTTPException(400, 'Aadhaar number must contain exactly 12 digits (numbers only).')
    pepper = os.getenv('AADHAAR_HASH_PEPPER', '')
    if len(pepper) < 32:
        log.error('AADHAAR_HASH_PEPPER is missing or shorter than 32 characters; failing closed.')
        raise HTTPException(503, 'Registration identity verification is temporarily unavailable.')
    digest = hmac.new(pepper.encode('utf-8'), value.encode('utf-8'), hashlib.sha256).hexdigest()
    return value[-4:], digest


def validate_participant(data):
    fields = ('name', 'email', 'contact_number', 'participant_category', 'enrollment_number',
              'dob', 'course', 'school', 'organization', 'payment_receipt_url')
    clean = {}
    for field in fields:
        value = data.get(field) or ''
        if not isinstance(value, str) or len(value) > 2048:
            raise HTTPException(400, 'Invalid participant details.')
        clean[field] = value.strip()
    clean['email'] = clean['email'].lower()
    clean['participant_category'] = clean['participant_category'] or 'amity'
    if clean['participant_category'] not in ('amity', 'external'):
        raise HTTPException(400, 'Invalid participant category.')
    if not clean['name'] or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', clean['email']) or len(clean['contact_number']) < 7:
        raise HTTPException(400, 'Valid name, email and contact number are required.')

    # Mandatory 12-digit Aadhaar validation for both Amity and Non-Amity participants.
    # Never persist or expose the raw Aadhaar number.
    aadhaar_last4, aadhaar_hash = validate_aadhaar(data.get('aadhaar_number'))
    clean['aadhaar_last4'] = aadhaar_last4
    clean['aadhaar_hash'] = aadhaar_hash

    # DOB is mandatory for Non-Amity participants and optional for Amity students.
    required = ('enrollment_number', 'course', 'school') if clean['participant_category'] == 'amity' else ('dob', 'organization')
    if not all(clean[f] for f in required):
        raise HTTPException(400, 'Complete all required participant fields.')

    if clean['dob']:
        try:
            datetime.strptime(clean['dob'], '%Y-%m-%d')
        except ValueError:
            raise HTTPException(400, 'Date of birth must be a valid date.')
    else:
        clean['dob'] = None

    if clean['participant_category'] == 'amity':
        clean['organization'] = None
    else:
        for field in ('enrollment_number', 'course', 'school'):
            clean[field] = None
    sessions = data.get('selected_sessions', [])
    if not isinstance(sessions, list) or len(sessions) > 50 or any(not isinstance(s, str) for s in sessions):
        raise HTTPException(400, 'Invalid sessions.')
    clean['selected_sessions'] = sorted(set(sessions))
    return clean


def stripe_options():
    key = os.getenv('STRIPE_SECRET_KEY', '')
    # This implementation is deliberately sandbox-only until a production review.
    if not key.startswith('sk_test_'):
        raise HTTPException(503, 'Stripe test payments are not configured yet.')
    return {'api_key': key}


def make_router(db):
    router = APIRouter(prefix='/api')

    def rpc(name, **params):
        try:
            return db.rpc(name, params).execute().data
        except Exception as exc:
            message = str(exc)
            errors = {'reservation_not_found': (404, 'Reservation not found.'),
                      'event_not_found': (404, 'Event not found.'),
                      'duplicate_registration': (409, 'This email already has a registration or reservation.'),
                      'sold_out': (409, 'This event is sold out.'),
                      'registration_closed': (409, 'Registration is closed.'),
                      'idempotency_conflict': (409, 'Submission changed. Recover your existing reservation first.'),
                      'not_allocated': (409, 'This reservation is not available for payment.')}
            for code, (status, detail) in errors.items():
                if code in message:
                    raise HTTPException(status, detail) from exc
            log.error('Reservation database operation failed: %s', name)
            raise HTTPException(503, 'Reservation service unavailable. Retry using the same reservation.') from exc

    def get_row(rid):
        rows = db.table('seat_reservations').select('*').eq('id', rid).execute().data
        if not rows:
            raise HTTPException(404, 'Reservation not found.')
        return rows[0]

    def authorize(rid, token):
        try:
            UUID(rid)
        except ValueError:
            raise HTTPException(404, 'Reservation not found.')
        return rpc('queue_status', p_id=rid, p_token_hash=token_hash(token))

    def public_result(row):
        keys = ('id', 'event_id', 'state', 'expires_at', 'server_time', 'queue_position',
                'occupancy', 'amount_minor', 'currency', 'sold_out')
        result = {key: row.get(key) for key in keys}
        stages = row.get('occupancy_stages') or []
        result['waiting_stage'] = next((s['label'] for s in stages if float(row.get('occupancy', 0)) < s['below']), 'Waiting for a seat')
        if row['state'] == 'CONFIRMED':
            records = db.table('registrations').select('*').eq('id', row['registration_id']).execute().data
            if records:
                reg = records[0]
                image = qrcode.make(__import__('json').dumps({'uid': reg['uid'], 'token': reg['ticket_token'], 'event_id': reg['event_id']}, separators=(',', ':')))
                output = io.BytesIO()
                image.save(output, format='PNG')
                allowed = ('id', 'uid', 'name', 'email', 'participant_category', 'payable_amount', 'created_at', 'event_id')
                result['registration'] = {k: reg.get(k) for k in allowed}
                qr_base64 = base64.b64encode(output.getvalue()).decode()
                result['registration']['qr_ticket_url'] = 'data:image/png;base64,' + qr_base64
                send_demo_ticket(db, reg, qr_base64)
        return result

    def create_session(row):
        opts = stripe_options()
        started = datetime.fromisoformat(row['payment_started_at'])
        if datetime.now(timezone.utc) - started > timedelta(hours=23):
            # Never reuse a possibly evicted Stripe idempotency key to create a charge.
            raise HTTPException(503, 'Payment needs reconciliation. Please contact the organizer.')
        origin = os.getenv('APP_BASE_URL', '').rstrip('/')
        if not origin.startswith(('https://', 'http://localhost:')):
            raise HTTPException(503, 'Payment return URL is not configured.')
        session = stripe.checkout.Session.create(
            mode='payment', payment_method_types=['card'],
            client_reference_id=row['id'], metadata={'reservation_id': row['id']},
            line_items=[{'price_data': {'currency': row['currency'], 'unit_amount': row['amount_minor'],
                         'product_data': {'name': 'TEDx event registration'}}, 'quantity': 1}],
            success_url=f"{origin}/register/{row['event_id']}?payment=returned",
            cancel_url=f"{origin}/register/{row['event_id']}?payment=cancelled",
            idempotency_key=f"reservation-{row['id']}", **opts)
        rpc('queue_attach_payment', p_id=row['id'], p_session_id=session['id'])
        return session

    def verify_session(row, session):
        if (session.get('livemode') is not False or session.get('mode') != 'payment'
            or session.get('client_reference_id') != row['id']
            or session.get('metadata', {}).get('reservation_id') != row['id']
            or session.get('amount_total') != row['amount_minor']
            or session.get('currency') != row['currency']
            or (row.get('payment_session_id') and row['payment_session_id'] != session['id'])):
            raise HTTPException(409, 'Payment does not match this reservation.')
        if session.get('status') == 'complete' and session.get('payment_status') == 'paid':
            return rpc('queue_resolve_payment', p_id=row['id'], p_session_id=session['id'],
                       p_outcome='paid', p_payment_reference=session['payment_intent'])
        if session.get('status') == 'expired' and session.get('payment_status') == 'unpaid':
            return rpc('queue_resolve_payment', p_id=row['id'], p_session_id=session['id'],
                       p_outcome='expired', p_payment_reference=None)
        return row

    def reconcile(row, cancel=False):
        if row['state'] != 'PAYMENT_PENDING':
            return row, None
        opts = stripe_options()
        session = (stripe.checkout.Session.retrieve(row['payment_session_id'], **opts)
                   if row.get('payment_session_id') else create_session(row))
        deadline = datetime.fromisoformat(row['expires_at'])
        if session['status'] == 'open' and (cancel or datetime.now(timezone.utc) >= deadline):
            try:
                session = stripe.checkout.Session.expire(session['id'], **opts)
            except stripe.InvalidRequestError:
                # A payment may have completed between retrieve and expire.
                session = stripe.checkout.Session.retrieve(session['id'], **opts)
        return verify_session(row, session), session

    def reconcile_event(event_id):
        # Bounded work per request; scheduler + waiting clients keep progressing.
        rows = (db.table('seat_reservations').select('*').eq('event_id', event_id)
                .eq('state', 'PAYMENT_PENDING').lte('expires_at', datetime.now(timezone.utc).isoformat())
                .order('expires_at').limit(5).execute().data or [])
        for row in rows:
            try:
                reconcile(row)
            except Exception:
                log.warning('Payment reconciliation deferred for %s', row['id'])

    @router.post('/register')
    def register(data: dict, x_reservation_token: str = Header(default=''), idempotency_key: str = Header(default='')):
        digest = token_hash(x_reservation_token)
        if not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', idempotency_key):
            raise HTTPException(400, 'A valid idempotency key is required.')
        event_id = data.get('event_id')
        if not isinstance(event_id, str) or not event_id or len(event_id) > 200:
            raise HTTPException(400, 'Event ID is required.')
        participant = validate_participant(data)
        event_rows = db.table('active_events').select('*').eq('id', event_id).execute().data
        if event_rows:
            ev_cfg = normalize_event_config(event_rows[0].get('event_config'))
            if not ev_cfg['registration_open']:
                raise HTTPException(409, 'Registration is currently closed for this event.')
            if ev_cfg['registration_opens']:
                try:
                    opens_dt = datetime.fromisoformat(ev_cfg['registration_opens'].replace('Z', '+00:00'))
                    if opens_dt.tzinfo is None:
                        opens_dt = opens_dt.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) < opens_dt:
                        raise HTTPException(409, 'Registration has not opened yet for this event.')
                except ValueError:
                    pass
            cat = participant['participant_category']
            if not ev_cfg['categories'].get(cat, {}).get('enabled', True):
                label = 'Non-Amity Student' if cat == 'external' else 'Amity Student'
                raise HTTPException(409, f'{label} registration is currently closed for this event.')
        reconcile_event(event_id)
        row = rpc('queue_join', p_event_id=event_id, p_token_hash=digest,
                  p_idempotency_key=idempotency_key, p_participant=participant)
        return public_result(row)

    @router.get('/reservations/recover')
    def recover(event_id: str, x_reservation_token: str = Header(default=''), idempotency_key: str = Header(default='')):
        rows = (db.table('seat_reservations').select('id').eq('event_id', event_id)
                .eq('token_hash', token_hash(x_reservation_token)).eq('idempotency_key', idempotency_key).execute().data)
        if not rows:
            raise HTTPException(404, 'Reservation not found.')
        return status(rows[0]['id'], x_reservation_token)

    @router.get('/reservations/{reservation_id}')
    def status(reservation_id: str, x_reservation_token: str = Header(default='')):
        row = authorize(reservation_id, x_reservation_token)
        if row['state'] == 'WAITING':
            reconcile_event(row['event_id'])
        try:
            reconcile(row)
        except (stripe.StripeError, HTTPException):
            pass  # Keep the persisted pending state; never invent a payment result.
        return public_result(authorize(reservation_id, x_reservation_token))

    @router.post('/reservations/{reservation_id}/payment')
    def payment(reservation_id: str, x_reservation_token: str = Header(default='')):
        stripe_options()  # Check before changing the durable state.
        origin = os.getenv('APP_BASE_URL', '').rstrip('/')
        if not origin.startswith(('https://', 'http://localhost:')):
            raise HTTPException(503, 'Payment return URL is not configured.')
        row = rpc('queue_start_payment', p_id=reservation_id, p_token_hash=token_hash(x_reservation_token))
        try:
            row, session = reconcile(row)
        except stripe.StripeError as exc:
            raise HTTPException(503, 'Payment service unavailable. Retry to recover the same checkout.') from exc
        if not session or session.get('status') != 'open':
            raise HTTPException(409, 'Checkout has resolved. Refresh your reservation status.')
        return {'checkout_url': session['url']}

    @router.post('/reservations/{reservation_id}/cancel')
    def cancel(reservation_id: str, x_reservation_token: str = Header(default='')):
        row = authorize(reservation_id, x_reservation_token)
        try:
            reconcile(row, cancel=True)
        except stripe.StripeError as exc:
            raise HTTPException(503, 'Cancellation is awaiting payment verification. Retry safely.') from exc
        return public_result(rpc('queue_cancel', p_id=reservation_id, p_token_hash=token_hash(x_reservation_token)))

    @router.post('/payments/stripe/webhook')
    async def webhook(request: Request):
        secret = os.getenv('STRIPE_WEBHOOK_SECRET', '')
        if not secret:
            raise HTTPException(503, 'Webhook not configured.')
        body = await request.body()
        if len(body) > 1024 * 1024:
            raise HTTPException(413, 'Payload too large.')
        try:
            event = stripe.Webhook.construct_event(body, request.headers.get('stripe-signature', ''), secret)
        except (ValueError, stripe.SignatureVerificationError):
            raise HTTPException(400, 'Invalid webhook signature.')
        if event['type'] in ('checkout.session.completed', 'checkout.session.expired', 'checkout.session.async_payment_succeeded', 'checkout.session.async_payment_failed'):
            payload = event['data']['object']
            rid = payload.get('metadata', {}).get('reservation_id')
            if rid:
                row = get_row(rid)
                # Retrieve trusted current status; ignore stale or out-of-order notification claims.
                session = stripe.checkout.Session.retrieve(payload['id'], **stripe_options())
                verify_session(row, session)
        return {'received': True}

    @router.get('/internal/reconcile')
    def sweep(authorization: str = Header(default='')):
        import secrets
        expected = os.getenv('CRON_SECRET', '')
        if not expected or not secrets.compare_digest(authorization, 'Bearer ' + expected):
            raise HTTPException(401, 'Unauthorized')
        events = db.table('active_events').select('id').execute().data or []
        for event in events[:100]:
            reconcile_event(event['id'])
            rpc('queue_sweep', p_event_id=event['id'])
        return {'processed_events': min(len(events), 100)}

    return router
