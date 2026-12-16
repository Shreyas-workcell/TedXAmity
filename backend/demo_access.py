"""Optional shared-password gate applied to HTML, static files, and API routes."""
import base64
import os
import secrets
import hashlib
import hmac
import time
from http.cookies import SimpleCookie
from starlette.responses import PlainTextResponse


class DemoAccessMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        enabled = os.getenv('DEMO_MODE', '').lower() == 'true'
        if not enabled:
            return await self.app(scope, receive, send)
        path = scope.get('path', '')
        # These routes have independent signature/bearer validation, no data access.
        if path in ('/api/payments/stripe/webhook', '/api/internal/reconcile'):
            return await self.app(scope, receive, send)
        password = os.getenv('DEMO_PASSWORD', '')
        if len(password) < 20:
            return await PlainTextResponse('Private demo is not configured.', status_code=503)(scope, receive, send)
        headers = dict(scope['headers'])
        auth = headers.get(b'authorization', b'').decode('latin-1')
        expires = str(int(time.time()) + 28800)
        cookie_value = expires + '.' + hmac.new(password.encode(), expires.encode(), hashlib.sha256).hexdigest()
        cookie = SimpleCookie()
        try:
            cookie.load(headers.get(b'cookie', b'').decode('latin-1'))
        except Exception:
            pass
        cookie_valid = False
        try:
            deadline, signature = cookie['tedx_demo'].value.split('.', 1)
            expected = hmac.new(password.encode(), deadline.encode(), hashlib.sha256).hexdigest()
            cookie_valid = int(deadline) > time.time() and secrets.compare_digest(signature, expected)
        except (KeyError, ValueError):
            pass
        valid = bool(cookie_valid)
        try:
            scheme, encoded = auth.split(' ', 1)
            username, supplied = base64.b64decode(encoded, validate=True).decode().split(':', 1)
            valid = valid or scheme.lower() == 'basic' and secrets.compare_digest(username, 'demo') and secrets.compare_digest(supplied, password)
        except (ValueError, UnicodeError):
            pass
        if not valid:
            response = PlainTextResponse('Private faculty demo. Sign in with the shared demo credentials.', status_code=401,
                                         headers={'WWW-Authenticate': 'Basic realm="TEDx private demo", charset="UTF-8"', 'Cache-Control': 'no-store'})
            return await response(scope, receive, send)
        # Browser Basic auth occupies Authorization, which existing admin JWTs also use.
        # A scoped cookie lets existing admin Bearer requests pass without altering admin workflows.
        async def protected_send(message):
            if message['type'] == 'http.response.start':
                message['headers'] = list(message.get('headers', [])) + [(b'cache-control', b'private, no-store'), (b'x-robots-tag', b'noindex, nofollow')]
                message['headers'].append((b'set-cookie', f'tedx_demo={cookie_value}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=28800'.encode()))
            await send(message)
        return await self.app(scope, receive, protected_send)
