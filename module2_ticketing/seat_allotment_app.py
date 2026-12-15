import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from supabase import create_client
import uvicorn

from send_qr_tickets import send_pending_tickets, EVENT_ID

# Load .env from root or backend/
for env_path in (Path(".env"), Path("backend/.env")):
    if env_path.exists():
        load_dotenv(env_path)

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY")

if not all([SUPABASE_URL, SUPABASE_KEY]):
    raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY in .env")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
app = FastAPI(title="TEDx AUB — Auditorium Capacity & Ticket Allotment")

DEFAULT_CAPACITY = int(os.getenv("AUDITORIUM_CAPACITY", "460"))


class CapacityUpdate(BaseModel):
    total_seats: int


class AllotBatchRequest(BaseModel):
    uids: list[str]


def get_total_capacity() -> int:
    # Check active_events or events table first; fall back to DEFAULT_CAPACITY
    for table_name in ("active_events", "events"):
        try:
            res = supabase.table(table_name).select("total_seats, attendees").eq("id", EVENT_ID).execute()
            if res.data:
                row = res.data[0]
                if row.get("total_seats"):
                    return int(row["total_seats"])
                if row.get("attendees"):
                    digits = "".join(ch for ch in str(row["attendees"]) if ch.isdigit())
                    if digits:
                        return int(digits)
        except Exception:
            continue
    return DEFAULT_CAPACITY


@app.get("/api/capacity-state")
def get_capacity_state():
    total_seats = get_total_capacity()
    resp = (
        supabase.table("registrations")
        .select("id, uid, name, email, participant_category, course, school, organization, seat_number, email_sent, created_at")
        .eq("event_id", EVENT_ID)
        .order("created_at", desc=False)
        .execute()
    )
    rows = resp.data or []
    booked_count = sum(1 for r in rows if r.get("seat_number") == "ALLOTTED")
    remaining_seats = max(total_seats - booked_count, 0)

    return {
        "total_seats": total_seats,
        "booked_seats": booked_count,
        "remaining_seats": remaining_seats,
        "total_registrations": len(rows),
        "registrations": rows,
    }


@app.post("/api/update-capacity")
def update_capacity(payload: CapacityUpdate):
    if payload.total_seats < 1:
        raise HTTPException(status_code=400, detail="Total seats must be at least 1.")

    updated = False
    for table_name in ("active_events", "events"):
        try:
            res = (
                supabase.table(table_name)
                .update({"total_seats": payload.total_seats})
                .eq("id", EVENT_ID)
                .execute()
            )
            if res.data:
                updated = True
                break
        except Exception:
            continue

    if not updated:
        # Fallback: update attendees string if total_seats column isn't present
        for table_name in ("active_events", "events"):
            try:
                res = (
                    supabase.table(table_name)
                    .update({"attendees": str(payload.total_seats)})
                    .eq("id", EVENT_ID)
                    .execute()
                )
                if res.data:
                    updated = True
                    break
            except Exception:
                continue

    return {"status": "ok", "total_seats": payload.total_seats}


@app.post("/api/confirm-allotment")
def confirm_allotment(payload: AllotBatchRequest):
    if not payload.uids:
        raise HTTPException(status_code=400, detail="Select at least one participant UID.")

    state = get_capacity_state()
    already_allotted = {r["uid"] for r in state["registrations"] if r.get("seat_number") == "ALLOTTED"}
    new_uids = [u for u in payload.uids if u not in already_allotted]

    if len(new_uids) > state["remaining_seats"]:
        raise HTTPException(
            status_code=400,
            detail=f"Only {state['remaining_seats']} seat(s) remaining, but {len(new_uids)} selected.",
        )

    for uid in new_uids:
        supabase.table("registrations").update({"seat_number": "ALLOTTED"}).eq("event_id", EVENT_ID).eq("uid", uid).execute()

    return {"status": "ok", "allotted_count": len(new_uids)}


@app.post("/api/trigger-emails")
def trigger_emails():
    send_pending_tickets()
    return {"status": "ok", "message": "Triggered Resend QR ticket emails for all unsent registrations."}


@app.get("/", response_class=HTMLResponse)
def dashboard_ui():
    return """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>TEDx AUB — Auditorium Seat Capacity & Allotment</title>
  <style>
    body { font-family: 'Segoe UI', Arial, sans-serif; background: #0b0b0b; color: #f5f5f5; margin: 0; padding: 24px; }
    header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #262626; padding-bottom: 16px; margin-bottom: 24px; flex-wrap: wrap; gap: 12px; }
    h1 { margin: 0; font-size: 20px; color: #e62b1e; }
    .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 24px; }
    .stat-card { background: #141414; border: 1px solid #262626; border-radius: 12px; padding: 20px; }
    .stat-label { font-size: 12px; color: #a3a3a3; text-transform: uppercase; letter-spacing: 1px; }
    .stat-value { font-size: 32px; font-weight: bold; margin-top: 6px; }
    .progress-wrap { background: #141414; border: 1px solid #262626; border-radius: 12px; padding: 18px; margin-bottom: 24px; }
    .bar-bg { background: #262626; height: 14px; border-radius: 99px; overflow: hidden; margin-top: 10px; }
    .bar-fill { background: #e62b1e; height: 100%; width: 0%; transition: width 0.3s ease; }
    .panel { background: #141414; border: 1px solid #262626; border-radius: 12px; padding: 18px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; margin-top: 12px; }
    th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid #222; }
    th { color: #a3a3a3; font-size: 12px; text-transform: uppercase; }
    .badge { font-size: 11px; padding: 3px 10px; border-radius: 99px; background: #262626; color: #d4d4d4; }
    .badge.ok { background: #14532d; color: #86efac; }
    .btn { background: #e62b1e; color: #fff; border: none; padding: 10px 16px; border-radius: 8px; font-weight: bold; cursor: pointer; }
    .btn.secondary { background: #262626; }
    .btn:disabled { opacity: 0.4; cursor: not-allowed; }
    input[type="number"] { background: #1c1c1c; border: 1px solid #333; color: #fff; padding: 8px 10px; border-radius: 6px; width: 90px; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>TEDxAmityUniversityBengaluru — Admin Capacity &amp; Allotment</h1>
      <small style="color:#a3a3a3;">Tracks total auditorium capacity, confirmed seat bookings, and remaining seats without assigning specific seat numbers.</small>
    </div>
    <div style="display:flex; gap:10px; align-items:center;">
      <input type="number" id="capInput" min="1" placeholder="Capacity" />
      <button class="btn secondary" onclick="saveCapacity()">Update Total Seats</button>
      <button class="btn" id="allotBtn" onclick="allotSelected()" disabled>Confirm Seat Allotment</button>
      <button class="btn secondary" onclick="sendEmails()">Send QR Tickets</button>
    </div>
  </header>

  <div class="stats">
    <div class="stat-card">
      <div class="stat-label">Total Auditorium Capacity</div>
      <div class="stat-value" id="totalSeats">-</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Seats Booked / Allotted</div>
      <div class="stat-value" style="color:#e62b1e;" id="bookedSeats">-</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Remaining Seats Left</div>
      <div class="stat-value" style="color:#4ade80;" id="remainingSeats">-</div>
    </div>
  </div>

  <div class="progress-wrap">
    <div style="display:flex; justify-content:space-between; font-size:13px;">
      <span>Auditorium Fill Status</span>
      <span id="fillText">0% filled</span>
    </div>
    <div class="bar-bg"><div class="bar-fill" id="barFill"></div></div>
  </div>

  <div class="panel">
    <div style="display:flex; justify-content:space-between; align-items:center;">
      <h3 style="margin:0;">Registered Participants (<span id="regCount">0</span>)</h3>
      <button class="btn secondary" style="padding:6px 12px; font-size:12px;" onclick="selectAllUnallotted()">Select All Unallotted</button>
    </div>
    <table>
      <thead>
        <tr>
          <th style="width:32px;"><input type="checkbox" id="masterCheck" onclick="toggleAll(this)" /></th>
          <th>UID</th>
          <th>Participant Name</th>
          <th>Category</th>
          <th>Seat Status</th>
          <th>QR Email</th>
        </tr>
      </thead>
      <tbody id="regBody"></tbody>
    </table>
  </div>

  <script>
    let registrations = [];
    let selectedUids = new Set();

    async function loadState() {
      const res = await fetch("/api/capacity-state");
      const data = await res.json();
      registrations = data.registrations;
      selectedUids.clear();

      document.getElementById("totalSeats").innerText = data.total_seats;
      document.getElementById("bookedSeats").innerText = data.booked_seats;
      document.getElementById("remainingSeats").innerText = data.remaining_seats;
      document.getElementById("capInput").value = data.total_seats;
      document.getElementById("regCount").innerText = data.total_registrations;

      const pct = data.total_seats > 0 ? Math.min(100, Math.round((data.booked_seats / data.total_seats) * 100)) : 0;
      document.getElementById("fillText").innerText = `${pct}% filled (${data.booked_seats} / ${data.total_seats})`;
      document.getElementById("barFill").style.width = `${pct}%`;

      renderTable();
    }

    function renderTable() {
      const tbody = document.getElementById("regBody");
      tbody.innerHTML = registrations.map(r => {
        const isAllotted = r.seat_number === "ALLOTTED";
        const checked = selectedUids.has(r.uid) ? "checked" : "";
        return `
          <tr>
            <td><input type="checkbox" ${isAllotted ? "disabled" : ""} ${checked} onchange="toggleUid('${r.uid}', this.checked)" /></td>
            <td style="font-family:monospace; color:#e62b1e;">${r.uid}</td>
            <td><strong>${r.name}</strong><br><small style="color:#a3a3a3;">${r.email || ""}</small></td>
            <td>${(r.participant_category || "").toUpperCase()}</td>
            <td>${isAllotted ? '<span class="badge ok">Seat Confirmed</span>' : '<span class="badge">Pending</span>'}</td>
            <td>${r.email_sent ? '<span class="badge ok">Sent</span>' : '<span class="badge">Not Sent</span>'}</td>
          </tr>`;
      }).join("");
      updateBtn();
    }

    function toggleUid(uid, isChecked) {
      if (isChecked) selectedUids.add(uid);
      else selectedUids.delete(uid);
      updateBtn();
    }

    function toggleAll(master) {
      selectedUids.clear();
      if (master.checked) {
        registrations.filter(r => r.seat_number !== "ALLOTTED").forEach(r => selectedUids.add(r.uid));
      }
      renderTable();
    }

    function selectAllUnallotted() {
      selectedUids.clear();
      registrations.filter(r => r.seat_number !== "ALLOTTED").forEach(r => selectedUids.add(r.uid));
      renderTable();
    }

    function updateBtn() {
      const btn = document.getElementById("allotBtn");
      btn.disabled = selectedUids.size === 0;
      btn.innerText = selectedUids.size > 0 ? `Confirm Seat Allotment (${selectedUids.size})` : "Confirm Seat Allotment";
    }

    async function saveCapacity() {
      const val = parseInt(document.getElementById("capInput").value, 10);
      if (!val || val < 1) return alert("Enter a valid seat count.");
      const res = await fetch("/api/update-capacity", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ total_seats: val })
      });
      if (res.ok) await loadState();
    }

    async function allotSelected() {
      const res = await fetch("/api/confirm-allotment", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uids: Array.from(selectedUids) })
      });
      const data = await res.json();
      if (!res.ok) return alert(data.detail || "Could not allot seats.");
      alert(`Confirmed seat allotment for ${data.allotted_count} participant(s).`);
      await loadState();
    }

    async function sendEmails() {
      const res = await fetch("/api/trigger-emails", { method: "POST" });
      const data = await res.json();
      alert(data.message);
      await loadState();
    }

    loadState();
  </script>
</body>
</html>
    """


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8080)