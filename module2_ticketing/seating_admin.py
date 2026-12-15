import os
from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from send_qr_tickets import get_supabase

router = APIRouter()

ADMIN_SEATING_KEY = os.getenv("ADMIN_SEATING_KEY", "tedx_core_admin_2026")
TOTAL_AUDITORIUM_SEATS = 450


def is_valid_admin(key: str | None) -> bool:
    return bool(ADMIN_SEATING_KEY) and (key or "").strip() == ADMIN_SEATING_KEY


def verify_admin(key: str | None) -> None:
    if not is_valid_admin(key):
        raise HTTPException(status_code=401, detail="Unauthorized: Core Team Admin Key Required")


class SeatAssignRequest(BaseModel):
    registration_id: str
    seat_number: str | None = None


@router.get("/api/admin/seating")
def get_live_seating_data(
    key: str | None = Query(default=None),
    x_admin_key: str | None = Header(default=None),
):
    verify_admin(x_admin_key or key)
    supabase = get_supabase()
    res = (
        supabase.table("registrations")
        .select("id, uid, name, email, participant_category, seat_number, email_sent, checked_in, checked_in_at, created_at")
        .order("created_at", desc=False)
        .execute()
    )
    rows = res.data or []

    allotted = [r for r in rows if (r.get("seat_number") or "").strip()]
    unassigned = [r for r in rows if not (r.get("seat_number") or "").strip()]
    checked_in_count = sum(1 for r in rows if r.get("checked_in") is True)

    return {
        "summary": {
            "total_capacity": TOTAL_AUDITORIUM_SEATS,
            "total_registered": len(rows),
            "seats_allotted": len(allotted),
            "seats_remaining": max(0, TOTAL_AUDITORIUM_SEATS - len(allotted)),
            "unassigned_count": len(unassigned),
            "checked_in": checked_in_count,
        },
        "registrations": rows,
    }


@router.post("/api/admin/seating/assign")
def assign_or_clear_seat(
    body: SeatAssignRequest,
    key: str | None = Query(default=None),
    x_admin_key: str | None = Header(default=None),
):
    verify_admin(x_admin_key or key)
    supabase = get_supabase()
    clean_seat = (body.seat_number or "").strip() or None

    if clean_seat:
        if not clean_seat.isdigit() or not (1 <= int(clean_seat) <= TOTAL_AUDITORIUM_SEATS):
            raise HTTPException(status_code=400, detail="Seat number must be between 1 and 450")

        conflict = (
            supabase.table("registrations")
            .select("id, uid, name")
            .eq("seat_number", clean_seat)
            .neq("id", body.registration_id)
            .limit(1)
            .execute()
        )
        if conflict.data:
            holder = conflict.data[0]
            raise HTTPException(
                status_code=409,
                detail=f"Seat {clean_seat} is already allotted to {holder.get('name')} ({holder.get('uid')})",
            )

    updated = (
        supabase.table("registrations")
        .update({"seat_number": clean_seat})
        .eq("id", body.registration_id)
        .execute()
    )
    if not updated.data:
        raise HTTPException(status_code=404, detail="Registration record not found")

    return {"status": "updated", "seat_number": clean_seat}


@router.get("/admin/seating", response_class=HTMLResponse)
def admin_seating_dashboard(key: str | None = Query(default=None)):
    # Backend gate: do not serve dashboard HTML unless valid key is supplied
    if not is_valid_admin(key):
        error_msg = '<p style="color:#E62B1E;font-size:12px;margin-top:10px;">Invalid Admin Key</p>' if key is not None else ""
        return HTMLResponse(
            status_code=401 if key is not None else 200,
            content=f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TEDx Backend • Core Team Admin Login</title>
  <style>
    * {{ box-sizing:border-box; font-family:'Helvetica Neue', Arial, sans-serif; }}
    body {{ margin:0; background:#050505; color:#F5F5F5; display:flex; align-items:center; justify-content:center; min-height:100vh; }}
    .box {{ width:100%; max-width:380px; background:#0E0E0E; border:1px solid #222; border-radius:14px; padding:28px; text-align:center; }}
    input, button {{ width:100%; padding:11px 12px; border-radius:8px; border:1px solid #333; background:#141414; color:#fff; font-size:13px; margin-top:10px; }}
    button {{ background:#E62B1E; border-color:#E62B1E; font-weight:700; cursor:pointer; }}
  </style>
</head>
<body>
  <form class="box" method="GET" action="/admin/seating">
    <div style="font-size:18px;font-weight:800;margin-bottom:6px;"><span style="color:#E62B1E;">TEDx</span>AmityUniversityBengaluru</div>
    <h2 style="margin:6px 0 8px;">Backend Admin Only</h2>
    <p style="color:#888;font-size:13px;margin:0 0 12px;">Enter the core team key to unlock live seating (1–450).</p>
    <input type="password" name="key" placeholder="Enter Admin Key" required />
    <button type="submit">Unlock Backend Seating</button>
    {error_msg}
  </form>
</body>
</html>""",
        )

    safe_key = (key or "").strip()
    return HTMLResponse(
        content=f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TEDx Admin • Live Auditorium Seating (1–450)</title>
  <style>
    :root {{ --bg:#050505; --card:#0E0E0E; --border:#222; --red:#E62B1E; --green:#22C55E; --amber:#F59E0B; --blue:#38BDF8; --text:#F5F5F5; --muted:#888; }}
    * {{ box-sizing:border-box; font-family:'Helvetica Neue', Arial, sans-serif; }}
    body {{ margin:0; background:var(--bg); color:var(--text); }}
    header {{ display:flex; justify-content:space-between; align-items:center; padding:16px 28px; border-bottom:1px solid var(--border); background:#0A0A0A; }}
    .brand {{ font-size:20px; font-weight:800; }}
    .brand span {{ color:var(--red); }}
    .badge {{ font-size:11px; text-transform:uppercase; letter-spacing:1.2px; padding:4px 10px; border:1px solid var(--red); color:var(--red); border-radius:999px; }}
    .container {{ max-width:1360px; margin:24px auto; padding:0 20px; }}
    .stats {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:14px; margin-bottom:22px; }}
    .stat-card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }}
    .stat-label {{ font-size:12px; color:var(--muted); text-transform:uppercase; }}
    .stat-val {{ font-size:28px; font-weight:800; margin-top:6px; }}
    .layout {{ display:grid; grid-template-columns:2.3fr 1fr; gap:20px; }}
    @media(max-width:1024px){{ .layout{{ grid-template-columns:1fr; }} }}
    .panel {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:20px; overflow-x:auto; }}
    .stage {{ text-align:center; padding:10px; margin-bottom:18px; border-radius:8px; background:linear-gradient(90deg, #1a0505, #3b0a0a, #1a0505); border:1px solid var(--red); font-size:12px; letter-spacing:3px; font-weight:700; color:#fff; }}
    .row {{ display:flex; align-items:center; justify-content:center; gap:4px; margin-bottom:6px; white-space:nowrap; }}
    .aisle {{ width:16px; flex-shrink:0; }}
    .seat {{ width:28px; height:24px; border-radius:5px; border:1px solid #2E2E2E; background:#141414; color:#ccc; font-size:9px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; justify-content:center; flex-shrink:0; }}
    .seat:hover {{ border-color:#fff; }}
    .seat.booked {{ background:var(--red); border-color:var(--red); color:#fff; }}
    .seat.checkedin {{ background:var(--green); border-color:var(--green); color:#000; }}
    .seat.selected {{ outline:2px solid #fff; outline-offset:2px; }}
    .legend {{ display:flex; gap:16px; justify-content:center; margin-top:16px; font-size:12px; color:var(--muted); }}
    .dot {{ width:12px; height:12px; border-radius:3px; display:inline-block; vertical-align:middle; margin-right:5px; }}
    select, button {{ width:100%; padding:10px 12px; border-radius:8px; border:1px solid #333; background:#141414; color:#fff; font-size:13px; margin-top:8px; }}
    button.primary {{ background:var(--red); border-color:var(--red); font-weight:700; cursor:pointer; }}
    button.secondary {{ background:#1C1C1C; cursor:pointer; }}
    table {{ width:100%; border-collapse:collapse; font-size:12px; margin-top:12px; }}
    th, td {{ text-align:left; padding:8px; border-bottom:1px solid #1E1E1E; }}
    th {{ color:var(--muted); }}
  </style>
</head>
<body>
  <header>
    <div class="brand"><span>TEDx</span>AmityUniversityBengaluru</div>
    <div class="badge">Backend Admin Only • Seats 1–450</div>
  </header>

  <div class="container">
    <div class="stats">
      <div class="stat-card"><div class="stat-label">Total Registered</div><div class="stat-val" id="sTotal">0</div></div>
      <div class="stat-card"><div class="stat-label">Seats Taken</div><div class="stat-val" style="color:var(--red);" id="sAllotted">0</div></div>
      <div class="stat-card"><div class="stat-label">Seats Available (450)</div><div class="stat-val" style="color:var(--blue);" id="sRemaining">450</div></div>
      <div class="stat-card"><div class="stat-label">Unassigned</div><div class="stat-val" style="color:var(--amber);" id="sUnassigned">0</div></div>
      <div class="stat-card"><div class="stat-label">Checked In (Gate)</div><div class="stat-val" style="color:var(--green);" id="sChecked">0</div></div>
    </div>

    <div class="layout">
      <div class="panel">
        <div class="stage">TEDx RED CIRCLE STAGE</div>
        <div id="auditorium"></div>
        <div class="legend">
          <span><i class="dot" style="background:#141414;border:1px solid #333;"></i>Available (1–450)</span>
          <span><i class="dot" style="background:var(--red);"></i>Seat Taken</span>
          <span><i class="dot" style="background:var(--green);"></i>Checked In at Gate</span>
        </div>
      </div>

      <div class="panel">
        <h3 style="margin:0 0 6px;">Seat Allotment Control</h3>
        <p id="selectedLabel" style="color:var(--muted);font-size:13px;margin:0 0 10px;">Click any seat (1–450) on the map to allot or inspect.</p>
        <div id="holderInfo" style="font-size:13px;margin-bottom:10px;"></div>
        <label style="font-size:12px;color:var(--muted);">Assign Registered Attendee</label>
        <select id="attendeeSelect"></select>
        <button class="primary" onclick="saveSeat()">Confirm Seat Allotment</button>
        <button class="secondary" onclick="clearSeat()">Clear / Unassign Seat</button>
        <p id="actionMsg" style="font-size:12px;margin-top:10px;"></p>
      </div>
    </div>

    <div class="panel" style="margin-top:20px;">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <h3 style="margin:0;">Live Registrant &amp; Seat Roster</h3>
        <button class="secondary" style="width:auto;margin:0;" onclick="refreshData()">Refresh Live Data</button>
      </div>
      <table>
        <thead><tr><th>UID</th><th>Name</th><th>Category</th><th>Seat (1–450)</th><th>Email</th><th>Gate Status</th></tr></thead>
        <tbody id="rosterBody"></tbody>
      </table>
    </div>
  </div>

<script>
const TOTAL_SEATS = 450;
const SEATS_PER_ROW = 25;
const ADMIN_KEY = {safe_key!r};
let registrations = [];
let selectedSeat = null;

refreshData();
setInterval(refreshData, 15000);

async function refreshData() {{
  const res = await fetch("/api/admin/seating", {{ headers: {{ "x-admin-key": ADMIN_KEY }} }});
  if (!res.ok) return;
  const data = await res.json();
  registrations = data.registrations || [];
  document.getElementById("sTotal").textContent = data.summary.total_registered;
  document.getElementById("sAllotted").textContent = data.summary.seats_allotted;
  document.getElementById("sRemaining").textContent = data.summary.seats_remaining;
  document.getElementById("sUnassigned").textContent = data.summary.unassigned_count;
  document.getElementById("sChecked").textContent = data.summary.checked_in;
  renderMap();
  renderDropdown();
  renderRoster();
}}

function renderMap() {{
  const bySeat = {{}};
  registrations.forEach(r => {{ if (r.seat_number) bySeat[String(r.seat_number).trim()] = r; }});
  const container = document.getElementById("auditorium");
  container.innerHTML = "";

  for (let start = 1; start <= TOTAL_SEATS; start += SEATS_PER_ROW) {{
    const rowDiv = document.createElement("div");
    rowDiv.className = "row";
    for (let num = start; num < start + SEATS_PER_ROW && num <= TOTAL_SEATS; num++) {{
      if ((num - start) === 12) {{
        const aisle = document.createElement("div");
        aisle.className = "aisle";
        rowDiv.appendChild(aisle);
      }}
      const code = String(num);
      const holder = bySeat[code];
      const btn = document.createElement("div");
      btn.className = "seat" + (holder ? (holder.checked_in ? " checkedin" : " booked") : "") + (selectedSeat === code ? " selected" : "");
      btn.textContent = code;
      btn.title = holder ? `Seat ${{code}}: ${{holder.name}} (${{holder.uid}})` : `Seat ${{code}}: Available`;
      btn.onclick = () => selectSeat(code, holder);
      rowDiv.appendChild(btn);
    }}
    container.appendChild(rowDiv);
  }}
}}

function selectSeat(code, holder) {{
  selectedSeat = code;
  document.getElementById("selectedLabel").innerHTML = `Selected Seat: <strong style="color:#fff;">#${{code}}</strong>`;
  document.getElementById("holderInfo").innerHTML = holder
    ? `Currently allotted to <strong>${{holder.name}}</strong> (${{holder.uid}})`
    : `<span style="color:#22C55E;">Available for allotment</span>`;
  renderMap();
}}

function renderDropdown() {{
  const sel = document.getElementById("attendeeSelect");
  sel.innerHTML = `<option value="">-- Choose Registrant --</option>`;
  registrations.forEach(r => {{
    const tag = r.seat_number ? `[Seat #${{r.seat_number}}]` : "[Unassigned]";
    sel.innerHTML += `<option value="${{r.id}}">${{r.name}} (${{r.uid}}) ${{tag}}</option>`;
  }});
}}

function renderRoster() {{
  const tbody = document.getElementById("rosterBody");
  tbody.innerHTML = registrations.map(r => `
    <tr>
      <td><code>${{r.uid}}</code></td>
      <td>${{r.name || "-"}}</td>
      <td>${{(r.participant_category || "-").toUpperCase()}}</td>
      <td><strong>${{r.seat_number ? "#" + r.seat_number : "Unassigned"}}</strong></td>
      <td>${{r.email_sent ? "Sent" : "Pending"}}</td>
      <td style="color:${{r.checked_in ? "#22C55E" : "#888"}};">${{r.checked_in ? "PRESENT" : "Not Checked In"}}</td>
    </tr>
  `).join("");
}}

async function saveSeat() {{
  const regId = document.getElementById("attendeeSelect").value;
  if (!selectedSeat || !regId) {{ document.getElementById("actionMsg").textContent = "Select both a seat (1–450) and an attendee."; return; }}
  const res = await fetch("/api/admin/seating/assign", {{
    method: "POST",
    headers: {{ "Content-Type": "application/json", "x-admin-key": ADMIN_KEY }},
    body: JSON.stringify({{ registration_id: regId, seat_number: selectedSeat }})
  }});
  const out = await res.json();
  document.getElementById("actionMsg").textContent = res.ok ? `Allotted Seat #${{selectedSeat}} successfully.` : (out.detail || "Error");
  await refreshData();
}}

async function clearSeat() {{
  if (!selectedSeat) return;
  const holder = registrations.find(r => String(r.seat_number || "").trim() === selectedSeat);
  if (!holder) {{ document.getElementById("actionMsg").textContent = "Seat is already empty."; return; }}
  const res = await fetch("/api/admin/seating/assign", {{
    method: "POST",
    headers: {{ "Content-Type": "application/json", "x-admin-key": ADMIN_KEY }},
    body: JSON.stringify({{ registration_id: holder.id, seat_number: null }})
  }});
  document.getElementById("actionMsg").textContent = res.ok ? `Cleared Seat #${{selectedSeat}}.` : "Failed to clear seat.";
  await refreshData();
}}
</script>
</body>
</html>"""
    )