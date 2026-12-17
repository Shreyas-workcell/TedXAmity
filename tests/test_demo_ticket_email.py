import base64
import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

from backend.demo_ticket_email import send_demo_ticket


def test_demo_ticket_uses_only_configured_inbox_and_keeps_scanner_qr(monkeypatch):
    monkeypatch.setenv('DEMO_MODE', 'true')
    monkeypatch.setenv('SUPABASE_URL', 'https://nieenfllijnkjilpxemt.supabase.co')
    monkeypatch.setenv('DEMO_TICKET_EMAIL_RECIPIENT', 'inbox@example.com')
    monkeypatch.setenv('RESEND_API_KEY', 'fake-test-key')
    monkeypatch.setenv('RESEND_FROM_EMAIL', 'demo@example.com')
    record = {
        'id': 'demo-registration', 'uid': 'TEDX-FIXTURE',
        'event_id': 'faculty-free-demo', 'status': 'confirmed',
        'email': 'different@example.com', 'created_at': datetime.now(timezone.utc).isoformat(),
    }
    qr = base64.b64encode(b'qr bytes').decode()
    database = MagicMock()
    transport = MagicMock()
    transport.return_value.__enter__.return_value.read.return_value = b'{"id":"resend-id"}'
    monkeypatch.setattr('backend.demo_ticket_email.urlopen', transport)

    send_demo_ticket(database, record, qr)
    transport.assert_not_called()
    record['email'] = 'inbox@example.com'
    send_demo_ticket(database, record, qr)

    request = transport.call_args.args[0]
    payload = json.loads(request.data)
    assert payload['to'] == ['inbox@example.com']
    assert payload['attachments'] == [{'filename': 'TEDX-FIXTURE-qr.png', 'content': qr}]
    assert request.get_header('User-agent') == 'TedX-Amity-Demo/1.0'
    assert request.get_header('Idempotency-key') == 'tedx-demo-ticket/demo-registration'
    database.table.assert_called_once_with('registrations')
