"""Send a demo QR ticket through the team's existing Resend sender."""
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)


def send_demo_ticket(db, registration, qr_base64):
    recipient = os.getenv('DEMO_TICKET_EMAIL_RECIPIENT', '').strip().lower()
    sender = os.getenv('RESEND_FROM_EMAIL', '').strip()
    api_key = os.getenv('RESEND_API_KEY', '').strip()
    if (
        os.getenv('DEMO_MODE', '').lower() != 'true'
        or os.getenv('SUPABASE_URL', '').rstrip('/') != 'https://nieenfllijnkjilpxemt.supabase.co'
        or not (recipient and sender and api_key)
        or registration.get('event_id') != 'faculty-free-demo'
        or registration.get('status') != 'confirmed'
        or registration.get('email_sent')
        or registration.get('email', '').strip().lower() != recipient
    ):
        return
    try:
        created_at = datetime.fromisoformat(registration['created_at'])
        # Resend retains idempotency keys for 24 hours. Bound retries to that window.
        if datetime.now(timezone.utc) - created_at >= timedelta(hours=23):
            return
        uid = registration['uid']
        payload = {
            'from': sender,
            'to': [recipient],
            'subject': f'TEDx Amity demo registration confirmed — {uid}',
            'text': 'Your free demo registration is confirmed. Show the attached QR at the demo volunteer scanner.',
            'attachments': [{'filename': f'{uid}-qr.png', 'content': qr_base64}],
        }
        request = Request('https://api.resend.com/emails', data=json.dumps(payload).encode(), headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'User-Agent': 'TedX-Amity-Demo/1.0',
            'Idempotency-Key': f'tedx-demo-ticket/{registration["id"]}',
        })
        with urlopen(request, timeout=5) as response:
            if not json.load(response).get('id'):
                return
        db.table('registrations').update({
            'email_sent': True,
            'email_sent_at': datetime.now(timezone.utc).isoformat(),
        }).eq('id', registration['id']).eq('event_id', 'faculty-free-demo').execute()
    except HTTPError as exc:
        # Resend error messages may contain the recipient. Log only the public error type.
        error_type = 'unknown'
        with exc:
            try:
                provider_type = json.loads(exc.read(4096)).get('name')
                if isinstance(provider_type, str) and provider_type.isascii() and provider_type.replace('_', '').isalnum() and len(provider_type) <= 48:
                    error_type = provider_type
            except (ValueError, AttributeError, OSError):
                pass
        log.warning('Demo ticket email rejected: HTTP %s (%s)', exc.code, error_type)
    except Exception as exc:
        log.warning('Demo ticket email attempt failed: %s', type(exc).__name__)
