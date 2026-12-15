import base64
import io
import os
from datetime import datetime, timezone
import qrcode
from qrcode.constants import ERROR_CORRECT_H
import resend
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = os.getenv(
    "RESEND_FROM_EMAIL",
    "TEDxAmityUniversityBengaluru <onboarding@resend.dev>",
)
WEBSITE_URL = os.getenv(
    "WEBSITE_URL",
    "https://tedx-amity-bengaluru.preview.emergentagent.com",
)
TICKETING_BASE_URL = os.getenv(
    "TICKETING_BASE_URL",
    "https://tedxamity-backends.vercel.app",
).rstrip("/")

resend.api_key = RESEND_API_KEY


def get_supabase() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)


def generate_sequential_uid(supabase: Client, prefix: str = "TEDX2026") -> str:
    """
    Generates a zero-padded sequential UID (e.g., TEDX2026-0001, TEDX2026-0002)
    when a registration row is created outside Nikhil's frontend form without a UID.
    """
    res = supabase.table("registrations").select("id", count="exact", head=True).execute()
    next_num = (res.count or 0) + 1
    return f"{prefix}-{next_num:04d}"


def ensure_row_uid(supabase: Client, record: dict) -> str:
    """
    Returns Nikhil's existing UID if present; otherwise generates and persists
    a sequential UID on the row so emails and gate check-in always have one.
    """
    existing = (record.get("uid") or "").strip()
    if existing:
        return existing

    row_id = record.get("id")
    if not row_id:
        return ""

    new_uid = generate_sequential_uid(supabase)
    supabase.table("registrations").update({"uid": new_uid}).eq("id", row_id).execute()
    record["uid"] = new_uid
    return new_uid


def is_payment_confirmed(record: dict) -> bool:
    """
    Matches Nikhil's public.registrations schema without touching backend/server.py:
    - Nikhil inserts rows with status='pending'.
    - Trigger the QR ticket email once status is updated to approved/confirmed/verified/paid
      (or if payment_status is confirmed).
    """
    status = str(record.get("status") or record.get("payment_status") or "").strip().lower()
    if status:
        return status in {"approved", "confirmed", "verified", "paid", "completed", "success"}
    return bool(str(record.get("qr_ticket_url") or "").strip())


def build_gate_qr_png_bytes(uid: str) -> bytes:
    """
    Generate a high-contrast, gate-scannable QR PNG encoding the live check-in URL.
    Scanning at the auditorium entrance opens /checkin/{uid} and marks the attendee Present.
    """
    checkin_url = f"{TICKETING_BASE_URL}/checkin/{uid.strip()}"
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(checkin_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#000000", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_active_event_details(supabase: Client, event_id: str | None = None) -> dict:
    details = {
        "title": "TEDxAmityUniversityBengaluru",
        "theme": "Official Digital Entry Pass",
        "date": "Upcoming TEDx Event (Check Website for Schedule)",
        "venue": "Central Auditorium, Amity University Bengaluru",
        "reporting_time": os.getenv("EVENT_REPORTING_TIME", "9:30 AM"),
        "reporting_point": os.getenv(
            "EVENT_REPORTING_POINT", "Rear Entrance – Registration Desk"
        ),
        "event_time": os.getenv("EVENT_TIME", "10:00 AM onwards"),
    }

    query = supabase.table("active_events").select("*")
    if event_id:
        query = query.eq("id", event_id)
    else:
        query = query.eq("is_active", True)

    res = query.limit(1).execute()
    row = res.data[0] if res.data else None
    if row:
        if row.get("title"):
            details["title"] = row["title"]
        if row.get("theme"):
            details["theme"] = row["theme"]
        if row.get("date") or row.get("event_date"):
            details["date"] = str(row.get("date") or row.get("event_date"))
        if row.get("venue"):
            details["venue"] = row["venue"]

    return details


def build_tedx_ticket_html(person: dict, event: dict) -> str:
    attendee_name = (person.get("name") or "Participant").strip()
    attendee_email = (person.get("email") or "").strip()
    uid = (person.get("uid") or "").strip()
    category = (person.get("participant_category") or "Participant").upper()

    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
</head>
<body style="margin:0; padding:0; background-color:#000000; font-family:'Helvetica Neue', Helvetica, Arial, sans-serif; color:#ffffff;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#000000; padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px; background-color:#0A0A0A; border:1px solid #222222; border-radius:16px; overflow:hidden;">
          <tr>
            <td style="height:6px; background-color:#E62B1E; font-size:0; line-height:0;">&nbsp;</td>
          </tr>
          <tr>
            <td style="padding:28px 28px 18px 28px; text-align:left; border-bottom:1px solid #1C1C1C;">
              <span style="font-size:22px; font-weight:800; letter-spacing:-0.5px; color:#E62B1E;">TEDx</span><span style="font-size:20px; font-weight:700; color:#ffffff;">AmityUniversityBengaluru</span>
              <div style="margin-top:6px; font-size:11px; text-transform:uppercase; letter-spacing:1.5px; color:#888888;">
                {event['theme']} • Official Confirmation &amp; Digital Pass
              </div>
            </td>
          </tr>
          <tr>
            <td style="padding:24px 28px 14px 28px;">
              <p style="margin:0 0 10px 0; font-size:18px; font-weight:700; color:#ffffff;">
                Dear {attendee_name},
              </p>
              <p style="margin:0 0 10px 0; font-size:14px; line-height:1.6; color:#D4D4D4;">
                Greetings from the TEDx Organizing Team!
              </p>
              <p style="margin:0; font-size:14px; line-height:1.6; color:#B3B3B3;">
                Your registration and payment are confirmed. We are delighted to inform you that you have been selected to attend <strong style="color:#ffffff;">{event['title']}</strong> ({category}). Entry is permitted only to confirmed pass holders.
              </p>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:20px 28px 14px 28px;">
              <table role="presentation" cellspacing="0" cellpadding="0" style="background-color:#ffffff; padding:16px; border-radius:12px;">
                <tr>
                  <td>
                    <img src="cid:qrcode" alt="Live Gate Entry QR Code for {uid}" width="195" height="195" style="display:block; border:0;" />
                  </td>
                </tr>
              </table>
              <div style="margin-top:12px; font-family:monospace; font-size:14px; font-weight:700; letter-spacing:1.2px; color:#ffffff; background-color:#141414; display:inline-block; padding:7px 14px; border-radius:6px; border:1px solid #2A2A2A;">
                UID: {uid}
              </div>
              <div style="margin-top:6px; font-size:11px; color:#888888;">
                Issued exclusively to {attendee_name} ({attendee_email}) • Scan at auditorium entrance
              </div>
            </td>
          </tr>
          <tr>
            <td style="padding:8px 28px 14px 28px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#111111; border:1px solid #222222; border-radius:12px;">
                <tr>
                  <td style="padding:16px 20px;">
                    <div style="font-size:12px; text-transform:uppercase; letter-spacing:1.2px; color:#E62B1E; font-weight:700; margin-bottom:10px;">
                      Event Details
                    </div>
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="font-size:13px; line-height:1.6;">
                      <tr>
                        <td style="padding:4px 0; color:#888888; width:38%;">Date:</td>
                        <td style="padding:4px 0; color:#ffffff; font-weight:600;">{event['date']}</td>
                      </tr>
                      <tr>
                        <td style="padding:4px 0; color:#888888;">Venue:</td>
                        <td style="padding:4px 0; color:#ffffff; font-weight:600;">{event['venue']}</td>
                      </tr>
                      <tr>
                        <td style="padding:4px 0; color:#888888;">Reporting Time:</td>
                        <td style="padding:4px 0; color:#ffffff; font-weight:600;">{event['reporting_time']}</td>
                      </tr>
                      <tr>
                        <td style="padding:4px 0; color:#888888;">Reporting Point:</td>
                        <td style="padding:4px 0; color:#ffffff; font-weight:600;">{event['reporting_point']}</td>
                      </tr>
                      <tr>
                        <td style="padding:4px 0; color:#888888;">Event Time:</td>
                        <td style="padding:4px 0; color:#ffffff; font-weight:600;">{event['event_time']}</td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:6px 28px 18px 28px;">
              <div style="font-size:12px; text-transform:uppercase; letter-spacing:1.2px; color:#E62B1E; font-weight:700; margin-bottom:8px;">
                Important Instructions
              </div>
              <ul style="margin:0; padding-left:18px; font-size:13px; line-height:1.7; color:#B3B3B3;">
                <li>Carry a valid <strong style="color:#ffffff;">college ID card</strong> for gate verification.</li>
                <li>Keep mobile phones on <strong style="color:#ffffff;">silent mode</strong> during all sessions.</li>
                <li>Photography and video recording during talks are strictly discouraged.</li>
                <li>Be seated 15 minutes before the event begins.</li>
              </ul>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:4px 28px 20px 28px;">
              <a href="{WEBSITE_URL}" style="display:inline-block; background-color:#E62B1E; color:#ffffff; text-decoration:none; font-size:13px; font-weight:700; padding:11px 22px; border-radius:8px;">
                Explore Speakers &amp; Schedule on TEDx Website
              </a>
            </td>
          </tr>
          <tr>
            <td style="padding:0 28px 16px 28px;">
              <div style="border-top:1px dashed #2E2E2E; font-size:0; line-height:0;">&nbsp;</div>
            </td>
          </tr>
          <tr>
            <td style="padding:0 28px 28px 28px; font-size:13px; line-height:1.6; color:#999999;">
              We look forward to welcoming you to an inspiring day of ideas, conversations, and experiences.<br/><br/>
              <strong style="color:#ffffff;">Warm regards,</strong><br/>
              Team TEDx<br/>
              Amity University Bengaluru<br/>
              <span style="font-size:11px; color:#666666;">(Official Organizing Team)</span>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def send_single_ticket(record: dict) -> bool:
    row_id = record.get("id")
    recipient = (record.get("email") or "").strip()

    if not row_id or not recipient:
        return False

    if not is_payment_confirmed(record):
        return False

    supabase = get_supabase()
    uid = ensure_row_uid(supabase, record)
    if not uid:
        return False

    # Atomically claim row so concurrent Insert/Update webhooks never double-send
    claim = (
        supabase.table("registrations")
        .update(
            {
                "email_sent": True,
                "email_sent_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        .eq("id", row_id)
        .eq("email_sent", False)
        .execute()
    )
    if not claim.data:
        return False

    try:
        event = get_active_event_details(supabase, record.get("event_id"))
        html_body = build_tedx_ticket_html(record, event)
        qr_bytes = build_gate_qr_png_bytes(uid)
        qr_b64 = base64.b64encode(qr_bytes).decode("utf-8")

        resend.Emails.send(
            {
                "from": RESEND_FROM_EMAIL,
                "to": [recipient],
                "subject": f"Official Selection & TEDx Entry Pass — {uid}",
                "html": html_body,
                "attachments": [
                    {
                        "filename": f"{uid}-qr.png",
                        "content": qr_b64,
                        "content_type": "image/png",
                        "content_id": "qrcode",
                    }
                ],
            }
        )
        return True
    except Exception as exc:
        supabase.table("registrations").update(
            {"email_sent": False, "email_sent_at": None}
        ).eq("id", row_id).execute()
        print(f"[ERROR] Failed sending ticket for {uid}: {exc}")
        return False


def send_pending_tickets() -> None:
    supabase = get_supabase()
    res = (
        supabase.table("registrations")
        .select("*")
        .eq("email_sent", False)
        .execute()
    )
    rows = res.data or []
    print(f"Found {len(rows)} unsent registration(s).")
    for row in rows:
        if is_payment_confirmed(row):
            ok = send_single_ticket(row)
            print(f"  {row.get('uid')} -> {'SENT' if ok else 'SKIPPED/FAILED'}")


if __name__ == "__main__":
    send_pending_tickets()