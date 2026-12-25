"""Unit & boundary tests for event_config validation and reservation enforcement."""
import copy
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.event_config import (
    DEFAULT_EVENT_CONFIG,
    normalize_event_config,
    validate_event_config_update,
)
from backend.reservations import make_router, token_hash

TOKEN = "test_reservation_access_token_0123456789"
HEADERS = {"X-Reservation-Token": TOKEN, "Idempotency-Key": "cfg_submission_0123456789"}


def test_normalize_event_config_defaults_and_backward_compatibility():
    cfg = normalize_event_config(None)
    assert cfg["public_visible"] is True
    assert cfg["registration_open"] is True
    assert cfg["categories"]["amity"]["enabled"] is True
    assert cfg["categories"]["external"]["enabled"] is True
    assert len(cfg["benefits"]) == 2
    assert cfg["ticket"]["primary_color"] == "#E62B1E"
    assert cfg["waiting_screen"]["message"] == "Securing your TEDx seat..."
    assert cfg["form"]["fields"]["aadhaar_number"]["mandatory"] is True
    assert cfg["form"]["fields"]["dob_amity"]["mandatory"] is False


def test_normalize_ignores_invalid_colors_and_urls():
    cfg = normalize_event_config({
        "ticket": {
            "primary_color": "red;background:url(x)",
            "logo_url": "javascript:alert(1)",
        },
        "waiting_screen": {"theme": "unknown-theme"},
        "form": {"fields": {"aadhaar_number": {"enabled": False}}},
    })
    assert cfg["ticket"]["primary_color"] == DEFAULT_EVENT_CONFIG["ticket"]["primary_color"]
    assert cfg["ticket"]["logo_url"] == ""
    assert cfg["waiting_screen"]["theme"] == "tedx-dark"
    assert cfg["form"]["fields"]["aadhaar_number"]["enabled"] is True


def test_validate_accepts_valid_full_config():
    payload = copy.deepcopy(DEFAULT_EVENT_CONFIG)
    payload["ticket"]["primary_color"] = "#123456"
    payload["ticket"]["subtitle"] = "Special Edition"
    payload["ticket"]["logo_url"] = "https://example.com/logo.png"
    payload["benefits"] = [
        {"title": "Lunch", "description": "Hot meal", "icon": "utensils"},
        {"title": "Goodies", "description": "Swag kit", "icon": "gift"},
    ]
    payload["waiting_screen"]["theme"] = "crimson-pulse"
    payload["form"]["fields"]["dob_amity"]["enabled"] = False
    validated = validate_event_config_update(payload)
    assert validated["ticket"]["primary_color"] == "#123456"
    assert validated["form"]["fields"]["dob_amity"]["enabled"] is False
    assert validated["form"]["fields"]["aadhaar_number"]["enabled"] is True


@pytest.mark.parametrize("bad_patch", [
    {"ticket": {"primary_color": "not-a-hex"}},
    {"ticket": {"logo_url": "javascript:alert(1)"}},
    {"waiting_screen": {"theme": "rainbow"}},
    {"benefits": [{"title": "", "description": "x", "icon": "gift"}]},
    {"benefits": [{"title": "x", "description": "y", "icon": "hacked"}]},
    {"form": {"fields": {"aadhaar_number": {"enabled": False}}}},
    {"form": {"fields": {"dob_external": {"enabled": False}}}},
    {"categories": {"amity": {"enabled": False}, "external": {"enabled": False}}, "registration_open": True},
    {"registration_opens": "2027-02-01T00:00:00Z", "registration_closes": "2027-01-01T00:00:00Z"},
])
def test_validate_rejects_invalid_config_updates(bad_patch):
    with pytest.raises(HTTPException) as exc:
        validate_event_config_update(bad_patch)
    assert exc.value.status_code == 400


class _CfgQuery:
    def __init__(self, event_row):
        self.event_row = event_row

    def select(self, *_a, **_kw):
        return self

    def eq(self, *_a, **_kw):
        return self

    def lte(self, *_a, **_kw):
        return self

    def order(self, *_a, **_kw):
        return self

    def limit(self, *_a, **_kw):
        return self

    def execute(self):
        return SimpleNamespace(data=[self.event_row] if self.event_row else [])


class _CfgDB:
    def __init__(self, event_config):
        self.event_row = {"id": "cfg-ev", "event_config": event_config}
        self.rpc_called = False

    def table(self, name):
        if name == "active_events":
            return _CfgQuery(self.event_row)
        return _CfgQuery(None)

    def rpc(self, _name, _params):
        self.rpc_called = True
        raise AssertionError("RPC should not be reached when blocked by event_config")


def _valid_external_payload():
    return {
        "event_id": "cfg-ev",
        "participant_category": "external",
        "name": "Tester",
        "email": "tester@example.com",
        "contact_number": "9999900001",
        "aadhaar_number": "123456789012",
        "dob": "2002-05-15",
        "organization": "Test Org",
    }


def test_register_blocked_when_registration_closed(monkeypatch):
    monkeypatch.setenv("AADHAAR_HASH_PEPPER", "p" * 40)
    db = _CfgDB({"registration_open": False})
    app = FastAPI()
    app.include_router(make_router(db))
    client = TestClient(app)
    resp = client.post("/api/register", json=_valid_external_payload(), headers=HEADERS)
    assert resp.status_code == 409
    assert not db.rpc_called


def test_register_blocked_when_category_disabled(monkeypatch):
    monkeypatch.setenv("AADHAAR_HASH_PEPPER", "p" * 40)
    db = _CfgDB({"categories": {"amity": {"enabled": True}, "external": {"enabled": False}}})
    app = FastAPI()
    app.include_router(make_router(db))
    client = TestClient(app)
    resp = client.post("/api/register", json=_valid_external_payload(), headers=HEADERS)
    assert resp.status_code == 409
    assert "Non-Amity" in resp.json()["detail"]
    assert not db.rpc_called


def test_register_blocked_before_opening_time(monkeypatch):
    monkeypatch.setenv("AADHAAR_HASH_PEPPER", "p" * 40)
    db = _CfgDB({"registration_opens": "2099-01-01T00:00:00Z"})
    app = FastAPI()
    app.include_router(make_router(db))
    client = TestClient(app)
    resp = client.post("/api/register", json=_valid_external_payload(), headers=HEADERS)
    assert resp.status_code == 409
    assert "not opened yet" in resp.json()["detail"].lower()
    assert not db.rpc_called
