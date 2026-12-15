import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

MODULE_DIR = Path(__file__).resolve().parents[1]
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

from send_qr_tickets import get_supabase, is_payment_confirmed, send_single_ticket
from seating_admin import router as seating_router

app = FastAPI(title="TEDx Module 2 Ticketing & Gate Check-In")
app.include_router(seating_router)

WEBHOOK_SECRET = os.getenv("SUPABASE_WEBHOOK_SECRET", "")


@app.get("/")
def root_redirect():
    return RedirectResponse(url="/admin/seating")


@app.get("/health")
def health_check():
    return {"status": "ok", "module": "module2_ticketing"}


@app.post("/webhook/send-ticket")
def handle_supabase_registration(
    payload: dict,
    x_webhook_secret: str | None = Header(default=None),
):
    if WEBHOOK_SECRET and x_webhook_secret != WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    record = payload.get("record") or {}

    if record.get("email_sent") is True:
        return {"status": "ignored", "reason": "already_sent"}

    if not record.get("email"):
        return {"status": "ignored", "reason": "missing_email"}

    if not is_payment_confirmed(record):
        return {"status": "ignored", "reason": "payment_pending"}

    sent = send_single_ticket(record)
    return {
        "status": "sent" if sent else "failed",
        "uid": record.get("uid"),
    }


@app.get("/checkin/{uid}", response_class=HTMLResponse)
def auditorium_gate_checkin(uid: str):
    """
    Live auditorium entrance scanner endpoint.
    Scanning the attendee's email QR marks them Present in Supabase without exposing seat numbers.
    """
    clean_uid = uid.strip()
    supabase = get_supabase()
    res = (
        supabase.table("registrations")
        .select("*")
        .eq("uid", clean_uid)
        .limit(1)
        .execute()
    )
    person = res.data[0] if res.data else None

    if not person:
        return HTMLResponse(
            status_code=404,
            content=f"""
            <body style="background:#000;color:#fff;font-family:sans-serif;text-align:center;padding:48px;">
              <div style="max-width:420px;margin:auto;background:#140808;border:2px solid #E62B1E;border-radius:16px;padding:28px;">
                <h1 style="color:#E62B1E;margin:0 0 12px;">INVALID PASS</h1>
                <p>No registration found for UID: <strong>{clean_uid}</strong></p>
              </div>
            </body>""",
        )

    name = person.get("name") or "Attendee"
    category = (person.get("participant_category") or "Participant").upper()

    if person.get("checked_in") is True:
        prev_time = person.get("checked_in_at") or "earlier"
        return HTMLResponse(
            status_code=200,
            content=f"""
            <body style="background:#000;color:#fff;font-family:sans-serif;text-align:center;padding:48px;">
              <div style="max-width:420px;margin:auto;background:#1A1405;border:2px solid #F59E0B;border-radius:16px;padding:28px;">
                <h1 style="color:#F59E0B;margin:0 0 12px;">ALREADY CHECKED IN</h1>
                <p style="font-size:18px;margin:6px 0;"><strong>{name}</strong></p>
                <p style="color:#ccc;margin:4px 0;">UID: {clean_uid} • {category}</p>
                <p style="color:#F59E0B;font-size:13px;margin-top:14px;">First scanned at: {prev_time}</p>
              </div>
            </body>""",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    supabase.table("registrations").update(
        {"checked_in": True, "checked_in_at": now_iso}
    ).eq("id", person["id"]).execute()

    return HTMLResponse(
        status_code=200,
        content=f"""
        <body style="background:#000;color:#fff;font-family:sans-serif;text-align:center;padding:48px;">
          <div style="max-width:420px;margin:auto;background:#07170D;border:2px solid #22C55E;border-radius:16px;padding:28px;">
            <div style="color:#E62B1E;font-weight:800;letter-spacing:1px;margin-bottom:8px;">TEDxAmityUniversityBengaluru</div>
            <h1 style="color:#22C55E;margin:0 0 12px;">PRESENT • VERIFIED</h1>
            <p style="font-size:20px;margin:6px 0;"><strong>{name}</strong></p>
            <p style="color:#ccc;margin:4px 0;">UID: {clean_uid} • {category}</p>
            <p style="color:#888;font-size:12px;margin-top:14px;">Checked in at {now_iso}</p>
          </div>
        </body>""",
    )