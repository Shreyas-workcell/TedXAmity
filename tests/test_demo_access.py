"""Private demo authentication covers pages, assets and participant API routes."""
import hashlib
import hmac
import time

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from backend.demo_access import DemoAccessMiddleware
from backend.reservations import make_router
from tests.test_reservations_api import FakeDB


PASSWORD = "test-private-demo-password-0123456789"


@pytest.fixture
def gate(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")
    monkeypatch.setenv("CRON_SECRET", "cron_fixture")
    app = FastAPI()
    app.add_middleware(DemoAccessMiddleware)
    app.include_router(make_router(FakeDB()))

    @app.get("/")
    def page():
        return {"private": True}

    @app.get("/api/admin/fixture")
    def admin(authorization: str = Header(default="")):
        if authorization != "Bearer existing-admin-token":
            raise HTTPException(401)
        return {"admin": True}

    (tmp_path / "private.js").write_text("private faculty content")
    app.mount("/static", StaticFiles(directory=tmp_path))
    with TestClient(app, base_url="https://demo.example", raise_server_exceptions=False) as client:
        yield client


@pytest.mark.parametrize("path", ["/", "/static/private.js", "/api/admin/fixture", "/api/reservations/unknown", "/docs"])
def test_every_user_route_and_asset_requires_authentication(gate, path):
    response = gate.get(path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Basic ")
    assert response.headers["cache-control"] == "no-store"
    assert "private faculty content" not in response.text


@pytest.mark.parametrize("auth", [("demo", "wrong-password"), ("wrong-user", PASSWORD)])
def test_incorrect_shared_credentials_are_rejected(gate, auth):
    assert gate.get("/", auth=auth).status_code == 401


@pytest.mark.parametrize("authorization", ["Basic invalid!", "Basic ZGVtbw==", "Bearer arbitrary-token", "", "basic"])
def test_malformed_credentials_are_rejected(gate, authorization):
    assert gate.get("/", headers={"Authorization": authorization}).status_code == 401


def test_login_sets_secure_session_and_protects_static_responses(gate):
    response = gate.get("/", auth=("demo", PASSWORD))
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    for required in ("HttpOnly", "Secure", "SameSite=Strict", "Max-Age=28800", "Path=/"):
        assert required in cookie
    assert "no-store" in response.headers["cache-control"]
    asset = gate.get("/static/private.js")
    assert asset.status_code == 200
    assert "private faculty content" in asset.text
    assert "no-store" in asset.headers["cache-control"]


def test_existing_admin_bearer_authorization_works_after_demo_login(gate):
    assert gate.get("/", auth=("demo", PASSWORD)).status_code == 200
    response = gate.get("/api/admin/fixture", headers={"Authorization": "Bearer existing-admin-token"})
    assert response.status_code == 200
    # Demo access does not replace admin authentication.
    assert gate.get("/api/admin/fixture").status_code == 401


@pytest.mark.parametrize("kind", ["expired", "forged", "malformed"])
def test_expired_or_forged_cookie_cannot_open_private_content(gate, kind):
    deadline = str(int(time.time()) + (-10 if kind == "expired" else 1000))
    signature = hmac.new(PASSWORD.encode(), deadline.encode(), hashlib.sha256).hexdigest()
    value = deadline + "." + ("forged" if kind == "forged" else signature)
    if kind == "malformed":
        value = "invalid-cookie"
    response = gate.get("/static/private.js", headers={"Cookie": "tedx_demo=" + value})
    assert response.status_code == 401


def test_password_rotation_revokes_existing_session(gate, monkeypatch):
    assert gate.get("/", auth=("demo", PASSWORD)).status_code == 200
    monkeypatch.setenv("DEMO_PASSWORD", "rotated-demo-password-0123456789")
    assert gate.get("/").status_code == 401


@pytest.mark.parametrize("password", ["", "too-short"])
def test_missing_or_weak_demo_password_fails_closed(gate, monkeypatch, password):
    monkeypatch.setenv("DEMO_PASSWORD", password)
    assert gate.get("/").status_code == 503
    assert gate.get("/static/private.js").status_code == 503


def test_webhook_exemption_still_requires_real_signature(gate):
    response = gate.post("/api/payments/stripe/webhook", content=b"{}")
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid webhook signature."
    assert "www-authenticate" not in response.headers


def test_cron_exemption_still_requires_endpoint_secret(gate):
    response = gate.get("/api/internal/reconcile")
    assert response.status_code == 401
    assert response.json()["detail"] == "Unauthorized"
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("path", ["/api/payments/stripe/webhook/other", "/api/internal/reconcile/other"])
def test_webhook_exemption_does_not_open_path_prefix(gate, path):
    assert gate.get(path).status_code == 401


def test_non_demo_mode_retains_existing_application_behavior(gate, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    assert gate.get("/").status_code == 200
    assert "set-cookie" not in gate.get("/").headers
