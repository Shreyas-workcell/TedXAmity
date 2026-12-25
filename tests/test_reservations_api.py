"""HTTP boundary tests; allocation concurrency is tested against PostgreSQL separately.

Stripe network calls and Supabase RPC transport are replaced. These tests assert
that only authoritative provider results reach the database transition boundary.
They do not substitute for tests of the SQL capacity invariant.
"""
import copy
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import stripe
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.reservations import make_router, resolve_category_fee, token_hash


RID = "1228b6c6-4327-4da6-a868-92327903e051"
TOKEN = "test_reservation_access_token_0123456789"
HEADERS = {"X-Reservation-Token": TOKEN, "Idempotency-Key": "submission_0123456789"}
WEBHOOK_SECRET = "whsec_local_test_only"


def reservation(**changes):
    now = datetime.now(timezone.utc)
    row = {
        "id": RID, "event_id": "demo-event", "state": "PAYMENT_PENDING",
        "token_hash": token_hash(TOKEN), "idempotency_key": HEADERS["Idempotency-Key"],
        "payment_session_id": "cs_test_original", "payment_started_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=10)).isoformat(),
        "server_time": now.isoformat(), "amount_minor": 25000, "currency": "inr",
        "occupancy": 1, "occupancy_stages": [{"below": 1.01, "label": "Waiting for a seat"}],
        "registration_id": "reg-test", "queue_position": None,
    }
    row.update(changes)
    return row


def checkout(**changes):
    result = {
        "id": "cs_test_original", "livemode": False, "mode": "payment",
        "client_reference_id": RID, "metadata": {"reservation_id": RID},
        "amount_total": 25000, "currency": "inr", "status": "open",
        "payment_status": "unpaid", "payment_intent": "pi_test_original",
        "url": "https://checkout.stripe.com/test_fixture",
    }
    result.update(changes)
    return result


class Query:
    def __init__(self, db, table):
        self.db, self.table_name, self.filters = db, table, []
        self.maximum = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, field, value):
        self.filters.append(lambda row: row.get(field) == value)
        return self

    def lte(self, field, value):
        self.filters.append(lambda row: row.get(field, "") <= value)
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, maximum):
        self.maximum = maximum
        return self

    def execute(self):
        source = {
            "seat_reservations": [self.db.row],
            "registrations": [],
            "active_events": [{"id": "demo-event"}],
        }[self.table_name]
        rows = [copy.deepcopy(row) for row in source if all(test(row) for test in self.filters)]
        return SimpleNamespace(data=rows[:self.maximum] if self.maximum else rows)


class FakeDB:
    """Small RPC contract fake; intentionally not a SQL allocation emulator."""
    def __init__(self):
        self.row = reservation()
        self.calls = []
        self.failure = None

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params):
        def execute():
            self.calls.append((name, copy.deepcopy(params)))
            if self.failure:
                raise RuntimeError(self.failure)
            if name in ("queue_status", "queue_start_payment", "queue_cancel"):
                if params.get("p_id") != RID or params.get("p_token_hash") != self.row["token_hash"]:
                    raise RuntimeError("reservation_not_found")
            if name == "queue_start_payment":
                self.row["state"] = "PAYMENT_PENDING"
            elif name == "queue_attach_payment":
                self.row["payment_session_id"] = params["p_session_id"]
            elif name == "queue_resolve_payment":
                # Models only the response contract; SQL tests prove idempotency.
                self.row["state"] = "CONFIRMED" if params["p_outcome"] == "paid" else "EXPIRED"
            elif name == "queue_cancel" and self.row["state"] in ("WAITING", "ALLOCATED"):
                self.row["state"] = "CANCELLED"
            return SimpleNamespace(data=copy.deepcopy(self.row))
        return SimpleNamespace(execute=execute)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_local_fixture")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("APP_BASE_URL", "https://private-demo.example")
    monkeypatch.setenv("CRON_SECRET", "local-cron-secret")
    monkeypatch.setenv("AADHAAR_HASH_PEPPER", "test-pepper-secret-value-at-least-32-chars")
    db = FakeDB()
    create = Mock(return_value=checkout())
    retrieve = Mock(return_value=checkout())
    expire = Mock(return_value=checkout(status="expired"))
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", retrieve)
    monkeypatch.setattr(stripe.checkout.Session, "expire", expire)
    app = FastAPI()
    app.include_router(make_router(db))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(client=client, db=db, create=create, retrieve=retrieve, expire=expire)


def signed_event(event_type="checkout.session.completed", payload=None):
    event = {"id": "evt_test_original", "object": "event", "type": event_type,
             "data": {"object": payload or checkout(status="complete", payment_status="paid")}}
    body = json.dumps(event).encode()
    timestamp = int(time.time())
    signature = hmac.new(WEBHOOK_SECRET.encode(), str(timestamp).encode() + b"." + body, hashlib.sha256).hexdigest()
    return body, {"stripe-signature": f"t={timestamp},v1={signature}", "content-type": "application/json"}


def resolutions(api):
    return [params for name, params in api.db.calls if name == "queue_resolve_payment"]


def participant(**changes):
    result = {"event_id": "demo-event", "name": "Test Participant", "email": "TEST@example.com",
              "contact_number": "9999999999", "participant_category": "external",
              "aadhaar_number": "123456789012", "dob": "2002-05-15", "organization": "Test College"}
    result.update(changes)
    return result


def test_invalid_webhook_signature_cannot_retrieve_or_confirm(api):
    body, _ = signed_event()
    response = api.client.post("/api/payments/stripe/webhook", content=body,
                               headers={"stripe-signature": "t=1,v1=invalid"})
    assert response.status_code == 400
    api.retrieve.assert_not_called()
    assert not resolutions(api)


@pytest.mark.parametrize("changed", [
    {"amount_total": 1}, {"currency": "usd"}, {"livemode": True},
    {"client_reference_id": "another-reservation"}, {"metadata": {"reservation_id": "another-reservation"}},
    {"mode": "subscription"}, {"id": "cs_test_someone_else"},
])
def test_signed_webhook_with_mismatched_retrieved_payment_never_confirms(api, changed):
    api.retrieve.return_value = checkout(status="complete", payment_status="paid", **changed)
    body, headers = signed_event()
    response = api.client.post("/api/payments/stripe/webhook", content=body, headers=headers)
    assert response.status_code == 409
    assert not resolutions(api)
    assert api.db.row["state"] == "PAYMENT_PENDING"


def test_callback_claim_does_not_override_current_provider_status(api):
    body, headers = signed_event()  # Notification claims payment completed.
    response = api.client.post("/api/payments/stripe/webhook", content=body, headers=headers)
    assert response.status_code == 200
    api.retrieve.assert_called_once()
    assert not resolutions(api)  # Retrieved session is still open/unpaid.


def test_verified_success_and_duplicate_notifications_use_same_db_identity(api):
    api.retrieve.return_value = checkout(status="complete", payment_status="paid")
    body, headers = signed_event()
    for _ in range(2):
        assert api.client.post("/api/payments/stripe/webhook", content=body, headers=headers).status_code == 200
    assert resolutions(api) == [{"p_id": RID, "p_session_id": "cs_test_original", "p_outcome": "paid",
                                 "p_payment_reference": "pi_test_original"}] * 2
    assert api.db.row["state"] == "CONFIRMED"
    api.create.assert_not_called()


def test_late_expiry_notification_uses_current_paid_status(api):
    api.retrieve.return_value = checkout(status="complete", payment_status="paid")
    body, headers = signed_event("checkout.session.expired", checkout(status="expired"))
    assert api.client.post("/api/payments/stripe/webhook", content=body, headers=headers).status_code == 200
    assert resolutions(api)[0]["p_outcome"] == "paid"


def test_expiration_racing_payment_completion_retrieves_before_resolving(api):
    api.db.row["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    api.retrieve.side_effect = [checkout(), checkout(status="complete", payment_status="paid")]
    api.expire.side_effect = stripe.InvalidRequestError("Session is no longer open", "id")
    response = api.client.get(f"/api/reservations/{RID}", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["state"] == "CONFIRMED"
    assert api.retrieve.call_count == 2
    assert resolutions(api)[0]["p_outcome"] == "paid"


def test_expired_unpaid_session_is_authoritative_release(api):
    api.db.row["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    response = api.client.get(f"/api/reservations/{RID}", headers=HEADERS)
    assert response.status_code == 200
    api.expire.assert_called_once()
    assert resolutions(api)[0]["p_outcome"] == "expired"


@pytest.mark.parametrize("operation", ["retrieve", "expire"])
def test_payment_outage_does_not_release_expired_reservation(api, operation):
    api.db.row["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    getattr(api, operation).side_effect = stripe.APIConnectionError("Simulated network interruption")
    response = api.client.get(f"/api/reservations/{RID}", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["state"] == "PAYMENT_PENDING"
    assert not resolutions(api)


def test_cancel_waits_for_authoritative_expiration(api):
    response = api.client.post(f"/api/reservations/{RID}/cancel", headers=HEADERS)
    assert response.status_code == 200
    api.expire.assert_called_once()
    assert resolutions(api)[0]["p_outcome"] == "expired"


def test_cancel_during_provider_outage_never_calls_database_cancel(api):
    api.expire.side_effect = stripe.APIConnectionError("Simulated network interruption")
    response = api.client.post(f"/api/reservations/{RID}/cancel", headers=HEADERS)
    assert response.status_code == 503
    assert not resolutions(api)
    assert not any(name == "queue_cancel" for name, _ in api.db.calls)
    assert api.db.row["state"] == "PAYMENT_PENDING"


def test_checkout_retry_recovers_existing_session_without_new_charge(api):
    for _ in range(2):
        response = api.client.post(f"/api/reservations/{RID}/payment", headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["checkout_url"].startswith("https://checkout.stripe.com/")
    assert api.retrieve.call_count == 2
    api.create.assert_not_called()


def test_interrupted_session_creation_reuses_stripe_idempotency_key(api):
    api.db.row["payment_session_id"] = None
    api.create.side_effect = [stripe.APIConnectionError("Response lost"), checkout()]
    first = api.client.post(f"/api/reservations/{RID}/payment", headers=HEADERS)
    second = api.client.post(f"/api/reservations/{RID}/payment", headers=HEADERS)
    assert first.status_code == 503
    assert second.status_code == 200
    assert [call.kwargs["idempotency_key"] for call in api.create.call_args_list] == [f"reservation-{RID}"] * 2
    assert api.db.row["payment_session_id"] == "cs_test_original"


def test_missing_or_live_stripe_key_rejects_before_state_change(api, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_forbidden")
    api.db.row["state"] = "ALLOCATED"
    response = api.client.post(f"/api/reservations/{RID}/payment", headers=HEADERS)
    assert response.status_code == 503
    assert api.db.calls == []


@pytest.mark.parametrize("headers, expected", [({}, 401),
    ({"X-Reservation-Token": "short"}, 401),
    ({"X-Reservation-Token": "different_valid_token_01234567890123456789"}, 404)])
def test_status_requires_own_capability_token(api, headers, expected):
    response = api.client.get(f"/api/reservations/{RID}", headers=headers)
    assert response.status_code == expected
    api.retrieve.assert_not_called()


def test_status_rejects_invalid_reservation_identifier(api):
    assert api.client.get("/api/reservations/not-a-uuid", headers=HEADERS).status_code == 404
    assert not api.db.calls


def test_refresh_recovery_uses_token_event_and_submission_identity(api):
    response = api.client.get("/api/reservations/recover?event_id=demo-event", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["id"] == RID
    assert api.client.get("/api/reservations/recover?event_id=other-event", headers=HEADERS).status_code == 404
    changed = {**HEADERS, "Idempotency-Key": "other_submission_0123456789"}
    assert api.client.get("/api/reservations/recover?event_id=demo-event", headers=changed).status_code == 404


def test_registration_normalizes_details_and_keeps_idempotency(api):
    api.db.row["state"] = "ALLOCATED"
    for _ in range(2):
        response = api.client.post("/api/register", json=participant(), headers=HEADERS)
        assert response.status_code == 200
    joins = [params for name, params in api.db.calls if name == "queue_join"]
    assert len(joins) == 2 and joins[0] == joins[1]
    assert joins[0]["p_participant"]["email"] == "test@example.com"
    assert joins[0]["p_token_hash"] != TOKEN
    assert "token_hash" not in response.json()


@pytest.mark.parametrize("changes", [{"email": "invalid"}, {"organization": ""},
    {"participant_category": "unknown"}, {"contact_number": "1"},
    {"selected_sessions": "not-a-list"}, {"event_id": None}])
def test_invalid_registration_does_not_enter_queue(api, changes):
    assert api.client.post("/api/register", json=participant(**changes), headers=HEADERS).status_code == 400
    assert not api.db.calls


def test_missing_idempotency_key_cannot_submit(api):
    assert api.client.post("/api/register", json=participant(),
                           headers={"X-Reservation-Token": TOKEN}).status_code == 400
    assert not api.db.calls


def test_sweep_requires_secret_and_reconciles_without_browser(api):
    assert api.client.get("/api/internal/reconcile").status_code == 401
    assert not api.db.calls
    api.db.row["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    response = api.client.get("/api/internal/reconcile", headers={"Authorization": "Bearer local-cron-secret"})
    assert response.status_code == 200
    assert resolutions(api)[0]["p_outcome"] == "expired"
    assert any(name == "queue_sweep" for name, _ in api.db.calls)


def test_database_outage_is_retryable_without_checkout(api):
    api.db.failure = "database unavailable"
    response = api.client.get(f"/api/reservations/{RID}", headers=HEADERS)
    assert response.status_code == 503
    api.retrieve.assert_not_called()


def test_unsupported_webhook_type_does_not_mutate_reservation(api):
    body, headers = signed_event("customer.created")
    assert api.client.post("/api/payments/stripe/webhook", content=body, headers=headers).status_code == 200
    assert not api.db.calls
    api.retrieve.assert_not_called()


@pytest.mark.parametrize("bad_aadhaar", ["", "12345", "1234567890123", "12345678901a", "1234 5678 9012", None])
def test_invalid_aadhaar_is_rejected_before_queue(api, bad_aadhaar):
    response = api.client.post("/api/register", json=participant(aadhaar_number=bad_aadhaar), headers=HEADERS)
    assert response.status_code == 400
    assert not api.db.calls


def test_raw_aadhaar_is_never_stored_in_reservation_payload(api):
    api.db.row["state"] = "ALLOCATED"
    raw = "987654321098"
    expected_hmac = hmac.new(
        b"test-pepper-secret-value-at-least-32-chars",
        raw.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    response = api.client.post("/api/register", json=participant(aadhaar_number=raw), headers=HEADERS)
    assert response.status_code == 200
    stored = [params for name, params in api.db.calls if name == "queue_join"][0]["p_participant"]
    assert "aadhaar_number" not in stored
    assert stored["aadhaar_last4"] == "1098"
    assert stored["aadhaar_hash"] == expected_hmac
    assert stored["aadhaar_hash"] != hashlib.sha256(raw.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("bad_pepper", ["", "too-short-pepper"])
def test_missing_or_weak_aadhaar_pepper_fails_closed(api, monkeypatch, bad_pepper):
    monkeypatch.setenv("AADHAAR_HASH_PEPPER", bad_pepper)
    response = api.client.post("/api/register", json=participant(aadhaar_number="123456789012"), headers=HEADERS)
    assert response.status_code == 503
    assert "AADHAAR_HASH_PEPPER" not in response.text
    assert not api.db.calls


def test_amity_dob_is_optional_while_validating_if_provided(api):
    api.db.row["state"] = "ALLOCATED"
    base = {
        "event_id": "demo-event",
        "participant_category": "amity",
        "name": "Amity Student",
        "email": "student@amity.edu",
        "contact_number": "9876543210",
        "aadhaar_number": "123456789012",
        "dob": "",
        "enrollment_number": "A12345678",
        "course": "B.Tech CSE",
        "school": "ASET",
    }
    response = api.client.post("/api/register", json=base, headers=HEADERS)
    assert response.status_code == 200
    stored = [params for name, params in api.db.calls if name == "queue_join"][0]["p_participant"]
    assert stored["dob"] is None

    bad_dob = {**base, "dob": "invalid-date"}
    assert api.client.post("/api/register", json=bad_dob, headers=HEADERS).status_code == 400


def test_external_participant_requires_dob_and_organization(api):
    assert api.client.post("/api/register", json=participant(dob=""), headers=HEADERS).status_code == 400
    assert api.client.post("/api/register", json=participant(dob="not-a-date"), headers=HEADERS).status_code == 400
    assert api.client.post("/api/register", json=participant(organization=""), headers=HEADERS).status_code == 400
    assert not api.db.calls


def test_amity_participant_requires_amity_fields_and_aadhaar(api):
    base = {
        "event_id": "demo-event",
        "participant_category": "amity",
        "name": "Amity Student",
        "email": "student@amity.edu",
        "contact_number": "9876543210",
        "aadhaar_number": "123456789012",
        "dob": "2004-01-10",
        "enrollment_number": "A12345678",
        "course": "B.Tech CSE",
        "school": "ASET",
    }
    assert api.client.post("/api/register", json=base, headers=HEADERS).status_code == 200
    stored = [params for name, params in api.db.calls if name == "queue_join"][0]["p_participant"]
    assert stored["organization"] is None
    assert "aadhaar_number" not in stored
    assert stored["aadhaar_last4"] == "9012"


def test_resolve_category_fee_is_independent_and_defaults_to_499():
    default_event = {"is_paid": True}
    assert resolve_category_fee(default_event, "amity") == "499"
    assert resolve_category_fee(default_event, "external") == "499"

    custom_event = {"is_paid": True, "amity_fee_amount": "599", "external_fee_amount": "499"}
    assert resolve_category_fee(custom_event, "amity") == "599"
    assert resolve_category_fee(custom_event, "external") == "499"

    custom_external = {"is_paid": True, "amity_fee_amount": "499", "external_fee_amount": "799"}
    assert resolve_category_fee(custom_external, "amity") == "499"
    assert resolve_category_fee(custom_external, "external") == "799"

    assert resolve_category_fee({"is_paid": False, "amity_fee_amount": "599"}, "amity") == "Free"
    assert resolve_category_fee({"is_paid": True, "fee_amount": "500"}, "external") == "500"


def test_frontend_price_override_is_ignored(api):
    api.db.row["state"] = "ALLOCATED"
    tampered = participant(fee_amount="1", amount_minor=100, payable_amount="1")
    response = api.client.post("/api/register", json=tampered, headers=HEADERS)
    assert response.status_code == 200
    stored = [params for name, params in api.db.calls if name == "queue_join"][0]["p_participant"]
    assert "fee_amount" not in stored
    assert "amount_minor" not in stored
    assert "payable_amount" not in stored
