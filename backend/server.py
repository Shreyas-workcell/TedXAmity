from fastapi import FastAPI, APIRouter, HTTPException, Depends, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from supabase import create_client, Client
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
import bcrypt
import os
import asyncio
import logging
from collections import defaultdict
from pathlib import Path
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timezone, timedelta
import jwt
import uuid
import io
import json
import re
import secrets
import hashlib
import qrcode

ROOT_DIR = Path(__file__).resolve().parent
load_dotenv(ROOT_DIR.parent / '.env')
load_dotenv(ROOT_DIR / '.env', override=True)

# Supabase connection
supabase_url = os.environ['SUPABASE_URL']
supabase_key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or os.environ['SUPABASE_SERVICE_KEY']
supabase: Client = create_client(supabase_url, supabase_key)

# Admin credentials
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'TEDxAdmin@2026')
JWT_SECRET = os.environ.get('JWT_SECRET', 'tedx-secret-key-2026')

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")
security = HTTPBearer()

# Pydantic Models
class AdminLogin(BaseModel):
    username: str
    password: str

class AdminToken(BaseModel):
    access_token: str
    token_type: str = "bearer"

class VolunteerCreate(BaseModel):
    name: str
    phone_number: str
    college_email: str
    enrollment_number: str
    temporary_password: str

class VolunteerLogin(BaseModel):
    college_email: str
    password: str

class VolunteerPasswordUpdate(BaseModel):
    new_password: str

class VolunteerStatusUpdate(BaseModel):
    is_active: bool

class OfflineScan(BaseModel):
    registration_id: str
    uid: str
    scanned_at: datetime

class OfflineCheckInBatch(BaseModel):
    event_id: str
    scans: list[OfflineScan]

class Speaker(BaseModel):
    id: Optional[str] = None
    name: str
    designation: str
    talk_title: str
    bio: str
    image_url: str
    year: str
    event_id: Optional[str] = None

class TeamMember(BaseModel):
    id: Optional[str] = None
    name: str
    role: str
    image_url: str
    linkedin_url: Optional[str] = "#"
    order: Optional[int] = 0

class Event(BaseModel):
    id: Optional[str] = None
    title: str
    theme: str
    year: str
    description: str
    image_url: str
    attendees: str
    date: Optional[str] = None
    venue: Optional[str] = None

class EventImage(BaseModel):
    id: Optional[str] = None
    event_id: str
    image_url: str
    caption: Optional[str] = None

class UpcomingEvent(BaseModel):
    id: Optional[str] = None
    title: str
    theme: str
    date: str
    venue: str
    seats: str
    description: str
    poster_url: Optional[str] = None

class GalleryRow(BaseModel):
    id: Optional[str] = None
    row_number: int
    image_url: str
    position: int

class TeaserContent(BaseModel):
    id: Optional[str] = None
    content_type: str
    video_url: Optional[str] = None
    poster_url: Optional[str] = None
    is_active: bool = True

class ActiveEvent(BaseModel):
    id: Optional[str] = None
    title: str
    theme: str
    event_date: str
    venue: str
    description: str
    is_paid: bool = False
    fee_amount: Optional[str] = None
    payment_qr_url: Optional[str] = None
    payment_link: Optional[str] = None
    upi_id: Optional[str] = None
    total_seats: int
    seats_filled: int = 0
    is_active: bool = True
    registration_closes: Optional[str] = None

# Auth helper functions
def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(hours=24)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, JWT_SECRET, algorithm="HS256")
    return encoded_jwt

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        token = credentials.credentials
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        if payload.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Admin access required")
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


def verify_authenticated_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

    role = payload.get("role")
    if role == "admin":
        return payload
    if role != "volunteer" or not payload.get("volunteer_id"):
        raise HTTPException(status_code=403, detail="Scanner access required")

    volunteer = (
        supabase.table("volunteers")
        .select("id, name, college_email, is_active, must_change_password")
        .eq("id", payload["volunteer_id"])
        .limit(1)
        .execute()
    )
    if not volunteer.data or not volunteer.data[0].get("is_active"):
        raise HTTPException(status_code=403, detail="Volunteer account is inactive")

    profile = volunteer.data[0]
    return {
        **payload,
        "sub": profile["college_email"],
        "name": profile["name"],
        "must_change_password": profile["must_change_password"],
    }


def verify_scanner_access(payload: dict = Depends(verify_authenticated_user)):
    if payload.get("role") == "volunteer" and payload.get("must_change_password"):
        raise HTTPException(status_code=403, detail="Change the temporary password before scanning")
    return payload


# Auth endpoints
@api_router.post("/admin/login", response_model=AdminToken)
async def admin_login(credentials: AdminLogin):
    if credentials.username == ADMIN_USERNAME and credentials.password == ADMIN_PASSWORD:
        access_token = create_access_token({"sub": credentials.username, "role": "admin"})
        return {"access_token": access_token, "token_type": "bearer"}
    raise HTTPException(status_code=401, detail="Invalid credentials")

@api_router.get("/admin/verify")
async def verify_admin(payload: dict = Depends(verify_token)):
    return {"status": "authenticated", "user": payload.get("sub")}


@api_router.get("/auth/session")
async def get_auth_session(payload: dict = Depends(verify_authenticated_user)):
    return {
        "user": payload.get("sub"),
        "name": payload.get("name") or payload.get("sub"),
        "role": payload.get("role"),
        "volunteer_id": payload.get("volunteer_id"),
        "must_change_password": payload.get("must_change_password", False),
    }


@api_router.get("/admin/volunteers")
async def get_volunteers(payload: dict = Depends(verify_token)):
    response = (
        supabase.table("volunteers")
        .select("id, name, phone_number, college_email, enrollment_number, is_active, must_change_password, created_at")
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


@api_router.post("/admin/volunteers")
async def create_volunteer(volunteer: VolunteerCreate, payload: dict = Depends(verify_token)):
    name = volunteer.name.strip()
    phone_number = volunteer.phone_number.strip()
    college_email = volunteer.college_email.strip().lower()
    enrollment_number = volunteer.enrollment_number.strip()
    password_bytes = volunteer.temporary_password.encode("utf-8")

    if not all((name, phone_number, college_email, enrollment_number)):
        raise HTTPException(status_code=400, detail="All volunteer details are required")
    if not EMAIL_REGEX.match(college_email):
        raise HTTPException(status_code=400, detail="Enter a valid college email address")
    if len(password_bytes) < 12 or len(password_bytes) > 72:
        raise HTTPException(status_code=400, detail="Temporary password must be 12-72 bytes")

    record = {
        "name": name,
        "phone_number": phone_number,
        "college_email": college_email,
        "enrollment_number": enrollment_number,
        "password_hash": bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("ascii"),
        "is_active": True,
        "must_change_password": True,
    }
    try:
        response = supabase.table("volunteers").insert(record).execute()
    except Exception as exc:
        logger.exception("Failed creating volunteer")
        if "duplicate key" in str(exc).lower() or "unique" in str(exc).lower():
            raise HTTPException(status_code=409, detail="Email or enrollment number is already assigned")
        raise HTTPException(status_code=500, detail="Could not create volunteer")

    if not response.data:
        raise HTTPException(status_code=500, detail="Could not create volunteer")
    created = response.data[0]
    return {
        key: created[key]
        for key in (
            "id", "name", "phone_number", "college_email", "enrollment_number",
            "is_active", "must_change_password", "created_at",
        )
        if key in created
    }


@api_router.patch("/admin/volunteers/{volunteer_id}")
async def update_volunteer_status(
    volunteer_id: str,
    update: VolunteerStatusUpdate,
    payload: dict = Depends(verify_token),
):
    supabase.table("volunteers").update({"is_active": update.is_active}).eq(
        "id", volunteer_id
    ).execute()
    response = (
        supabase.table("volunteers")
        .select("id, is_active")
        .eq("id", volunteer_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=404, detail="Volunteer not found")
    return {"id": volunteer_id, "is_active": update.is_active}


@api_router.post("/volunteers/login")
async def volunteer_login(credentials: VolunteerLogin):
    college_email = credentials.college_email.strip().lower()
    response = (
        supabase.table("volunteers")
        .select("id, name, college_email, password_hash, is_active, must_change_password")
        .eq("college_email", college_email)
        .limit(1)
        .execute()
    )
    volunteer = response.data[0] if response.data else None
    valid_password = False
    if volunteer and volunteer.get("is_active"):
        try:
            valid_password = bcrypt.checkpw(
                credentials.password.encode("utf-8"),
                volunteer["password_hash"].encode("ascii"),
            )
        except (ValueError, TypeError):
            valid_password = False
    if not valid_password:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    access_token = create_access_token({
        "sub": volunteer["college_email"],
        "name": volunteer["name"],
        "role": "volunteer",
        "volunteer_id": volunteer["id"],
    })
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "name": volunteer["name"],
            "college_email": volunteer["college_email"],
            "role": "volunteer",
            "volunteer_id": volunteer["id"],
            "must_change_password": volunteer["must_change_password"],
        },
    }


@api_router.post("/volunteers/change-password")
async def change_volunteer_password(
    update: VolunteerPasswordUpdate,
    payload: dict = Depends(verify_authenticated_user),
):
    if payload.get("role") != "volunteer":
        raise HTTPException(status_code=403, detail="Volunteer access required")
    password_bytes = update.new_password.encode("utf-8")
    if len(password_bytes) < 12 or len(password_bytes) > 72:
        raise HTTPException(status_code=400, detail="Password must be 12-72 bytes")

    supabase.table("volunteers").update({
        "password_hash": bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("ascii"),
        "must_change_password": False,
    }).eq("id", payload["volunteer_id"]).eq("is_active", True).execute()
    response = (
        supabase.table("volunteers")
        .select("id")
        .eq("id", payload["volunteer_id"])
        .eq("is_active", True)
        .eq("must_change_password", False)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=403, detail="Volunteer account is inactive")
    return {"status": "updated"}


@api_router.get("/scanner/events")
async def get_scanner_events(payload: dict = Depends(verify_scanner_access)):
    response = (
        supabase.table("active_events")
        .select("id, title, event_date, venue")
        .eq("is_active", True)
        .order("event_date")
        .execute()
    )
    return response.data or []


@api_router.get("/scanner/events/{event_id}/roster")
async def get_scanner_roster(event_id: str, payload: dict = Depends(verify_scanner_access)):
    event = (
        supabase.table("active_events")
        .select("id")
        .eq("id", event_id)
        .eq("is_active", True)
        .limit(1)
        .execute()
    )
    if not event.data:
        raise HTTPException(status_code=404, detail="Event is not available for scanning")

    response = (
        supabase.table("registrations")
        .select("id, uid, name, enrollment_number, status, checked_in, checked_in_at")
        .eq("event_id", event_id)
        .ilike("status", "confirmed")
        .order("name")
        .execute()
    )
    attendees = response.data or []
    check_ins = (
        supabase.table("check_ins")
        .select("registration_id, volunteer_id, actor_name, scanned_at")
        .eq("event_id", event_id)
        .execute()
    )
    check_ins_by_registration = {
        row["registration_id"]: row for row in (check_ins.data or [])
    }
    return [
        {
            **attendee,
            "check_in": check_ins_by_registration.get(attendee["id"]),
        }
        for attendee in attendees
    ]


@api_router.post("/scanner/check-ins/sync")
async def sync_offline_check_ins(
    batch: OfflineCheckInBatch,
    payload: dict = Depends(verify_scanner_access),
):
    if not batch.scans or len(batch.scans) > 200:
        raise HTTPException(status_code=400, detail="Submit between 1 and 200 scans")

    event = (
        supabase.table("active_events")
        .select("id")
        .eq("id", batch.event_id)
        .eq("is_active", True)
        .limit(1)
        .execute()
    )
    if not event.data:
        raise HTTPException(status_code=404, detail="Event is not available for scanning")

    volunteer_id = payload.get("volunteer_id") if payload.get("role") == "volunteer" else None
    actor_name = payload.get("name") or payload.get("sub") or "Admin"
    results = []
    for scan in batch.scans:
        registration_response = (
            supabase.table("registrations")
            .select("id, uid, event_id, status")
            .eq("id", scan.registration_id)
            .eq("event_id", batch.event_id)
            .limit(1)
            .execute()
        )
        registration = registration_response.data[0] if registration_response.data else None
        if not registration or registration.get("uid") != scan.uid:
            results.append({"registration_id": scan.registration_id, "status": "not_found"})
            continue
        if (registration.get("status") or "").strip().lower() != "confirmed":
            results.append({"registration_id": scan.registration_id, "status": "not_confirmed"})
            continue

        scanned_at = scan.scanned_at
        if scanned_at.tzinfo is None:
            scanned_at = scanned_at.replace(tzinfo=timezone.utc)
        else:
            scanned_at = scanned_at.astimezone(timezone.utc)

        rpc_response = supabase.rpc("record_offline_check_in", {
            "p_event_id": batch.event_id,
            "p_registration_id": scan.registration_id,
            "p_volunteer_id": volunteer_id,
            "p_actor_role": payload.get("role", "admin"),
            "p_actor_name": actor_name,
            "p_scanned_at": scanned_at.isoformat(),
        }).execute()
        record = rpc_response.data[0] if rpc_response.data else None
        if not record:
            raise HTTPException(status_code=500, detail="Check-in could not be synchronized")
        results.append({
            "registration_id": scan.registration_id,
            "status": "already_checked_in" if record["already_checked_in"] else "checked_in",
            "checked_in_at": record["scanned_at"],
            "volunteer_id": record.get("volunteer_id"),
            "volunteer_name": record.get("actor_name"),
        })

    return {"results": results}


@api_router.get("/admin/check-ins")
async def get_admin_check_ins(
    event_id: Optional[str] = None,
    payload: dict = Depends(verify_token),
):
    query = (
        supabase.table("check_ins")
        .select("id, event_id, registration_id, volunteer_id, actor_role, actor_name, scanned_at")
        .order("scanned_at", desc=True)
        .limit(500)
    )
    if event_id:
        query = query.eq("event_id", event_id)
    response = query.execute()
    records = response.data or []
    if not records:
        return []

    registration_ids = list({record["registration_id"] for record in records})
    registration_response = (
        supabase.table("registrations")
        .select("id, uid, name, email, enrollment_number")
        .in_("id", registration_ids)
        .execute()
    )
    registrations_by_id = {
        row["id"]: row for row in (registration_response.data or [])
    }
    return [
        {**record, "attendee": registrations_by_id.get(record["registration_id"])}
        for record in records
    ]


@api_router.get("/admin/check-ins/export")
async def export_admin_check_ins(
    event_id: str,
    payload: dict = Depends(verify_token),
):
    event_response = (
        supabase.table("active_events")
        .select("id, title, event_date")
        .eq("id", event_id)
        .limit(1)
        .execute()
    )
    if not event_response.data:
        raise HTTPException(status_code=404, detail="Event not found")
    event = event_response.data[0]

    check_ins = []
    page_size = 500
    offset = 0
    while True:
        response = (
            supabase.table("check_ins")
            .select("event_id, registration_id, volunteer_id, actor_role, actor_name, scanned_at")
            .eq("event_id", event_id)
            .order("scanned_at", desc=True)
            .range(offset, offset + page_size - 1)
            .execute()
        )
        page = response.data or []
        if not page:
            break
        check_ins.extend(page)
        offset += len(page)

    registration_ids = list({record["registration_id"] for record in check_ins})
    volunteer_ids = list({
        record["volunteer_id"]
        for record in check_ins
        if record.get("volunteer_id")
    })
    registrations_by_id = {}
    volunteers_by_id = {}

    for batch_start in range(0, len(registration_ids), page_size):
        registration_batch = registration_ids[batch_start:batch_start + page_size]
        response = (
            supabase.table("registrations")
            .select("id, name, email, enrollment_number, uid")
            .in_("id", registration_batch)
            .execute()
        )
        registrations_by_id.update({
            row["id"]: row for row in (response.data or [])
        })

    for batch_start in range(0, len(volunteer_ids), page_size):
        volunteer_batch = volunteer_ids[batch_start:batch_start + page_size]
        response = (
            supabase.table("volunteers")
            .select("id, college_email")
            .in_("id", volunteer_batch)
            .execute()
        )
        volunteers_by_id.update({
            row["id"]: row for row in (response.data or [])
        })

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Attendance"
    headers = [
        "Event",
        "Event Date",
        "Attendee Name",
        "Attendee Email",
        "Enrollment Number",
        "Ticket UID",
        "Registration ID",
        "Checked In At (UTC)",
        "Checked In By",
        "Scanner Role",
        "Volunteer ID",
        "Volunteer Email",
    ]
    worksheet.append(headers)
    for cell in worksheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(fill_type="solid", fgColor="C41230")

    def safe_cell(value):
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
            return f"'{value}"
        return value

    for record in check_ins:
        attendee = registrations_by_id.get(record["registration_id"], {})
        volunteer_id = record.get("volunteer_id")
        volunteer = volunteers_by_id.get(volunteer_id, {})
        worksheet.append([
            safe_cell(event.get("title")),
            safe_cell(event.get("event_date")),
            safe_cell(attendee.get("name")),
            safe_cell(attendee.get("email")),
            safe_cell(attendee.get("enrollment_number")),
            safe_cell(attendee.get("uid")),
            safe_cell(record.get("registration_id")),
            safe_cell(record.get("scanned_at")),
            safe_cell(record.get("actor_name")),
            safe_cell(record.get("actor_role")),
            safe_cell(volunteer_id),
            safe_cell(volunteer.get("college_email")),
        ])

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    for column, width in {
        "A": 30, "B": 20, "C": 28, "D": 32, "E": 22, "F": 22,
        "G": 38, "H": 28, "I": 26, "J": 16, "K": 38, "L": 32,
    }.items():
        worksheet.column_dimensions[column].width = width

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    event_slug = re.sub(r"[^A-Za-z0-9]+", "-", event.get("title") or "").strip("-").lower()
    filename = f"attendance-{event_slug or 'event'}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# Speaker endpoints
@api_router.get("/speakers", response_model=List[Speaker])
async def get_speakers():
    return fetch_rows('speakers', transform=lambda query: query.order('year', desc=True))

@api_router.post("/admin/speakers", response_model=Speaker)
async def create_speaker(speaker: Speaker, payload: dict = Depends(verify_token)):
    speaker_dict = speaker.model_dump()
    speaker_dict['id'] = str(uuid.uuid4())
    response = supabase.table('speakers').insert(speaker_dict).execute()
    return response.data[0]

@api_router.put("/admin/speakers/{speaker_id}", response_model=Speaker)
async def update_speaker(speaker_id: str, speaker: Speaker, payload: dict = Depends(verify_token)):
    speaker_dict = speaker.model_dump()
    speaker_dict.pop('id', None)
    response = supabase.table('speakers').update(speaker_dict).eq('id', speaker_id).execute()
    return response.data[0]

@api_router.delete("/admin/speakers/{speaker_id}")
async def delete_speaker(speaker_id: str, payload: dict = Depends(verify_token)):
    supabase.table('speakers').delete().eq('id', speaker_id).execute()
    return {"status": "deleted"}

# Team endpoints
@api_router.get("/team", response_model=List[TeamMember])
async def get_team():
    return fetch_rows('team_members', transform=lambda query: query.order('order'))

@api_router.post("/admin/team", response_model=TeamMember)
async def create_team_member(member: TeamMember, payload: dict = Depends(verify_token)):
    member_dict = member.model_dump()
    member_dict['id'] = str(uuid.uuid4())
    response = supabase.table('team_members').insert(member_dict).execute()
    return response.data[0]

@api_router.put("/admin/team/{member_id}", response_model=TeamMember)
async def update_team_member(member_id: str, member: TeamMember, payload: dict = Depends(verify_token)):
    member_dict = member.model_dump()
    member_dict.pop('id', None)
    response = supabase.table('team_members').update(member_dict).eq('id', member_id).execute()
    return response.data[0]

@api_router.delete("/admin/team/{member_id}")
async def delete_team_member(member_id: str, payload: dict = Depends(verify_token)):
    supabase.table('team_members').delete().eq('id', member_id).execute()
    return {"status": "deleted"}

# Event endpoints
@api_router.get("/events", response_model=List[Event])
async def get_events():
    return fetch_rows('events', transform=lambda query: query.order('year', desc=True))

@api_router.get("/events/{event_id}", response_model=Event)
async def get_event(event_id: str):
    response = supabase.table('events').select("*").eq('id', event_id).execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Event not found")
    return response.data[0]

@api_router.post("/admin/events", response_model=Event)
async def create_event(event: Event, payload: dict = Depends(verify_token)):
    event_dict = event.model_dump()
    event_dict['id'] = str(uuid.uuid4())
    response = supabase.table('events').insert(event_dict).execute()
    return response.data[0]

@api_router.put("/admin/events/{event_id}", response_model=Event)
async def update_event(event_id: str, event: Event, payload: dict = Depends(verify_token)):
    event_dict = event.model_dump()
    event_dict.pop('id', None)
    response = supabase.table('events').update(event_dict).eq('id', event_id).execute()
    return response.data[0]

@api_router.delete("/admin/events/{event_id}")
async def delete_event(event_id: str, payload: dict = Depends(verify_token)):
    supabase.table('events').delete().eq('id', event_id).execute()
    return {"status": "deleted"}

# Event images endpoints
@api_router.get("/events/{event_id}/images", response_model=List[EventImage])
async def get_event_images(event_id: str):
    return fetch_rows('event_images', transform=lambda query: query.eq('event_id', event_id))

@api_router.post("/admin/events/{event_id}/images", response_model=EventImage)
async def add_event_image(event_id: str, image: EventImage, payload: dict = Depends(verify_token)):
    image_dict = image.model_dump()
    image_dict['id'] = str(uuid.uuid4())
    image_dict['event_id'] = event_id
    response = supabase.table('event_images').insert(image_dict).execute()
    return response.data[0]

@api_router.delete("/admin/events/images/{image_id}")
async def delete_event_image(image_id: str, payload: dict = Depends(verify_token)):
    supabase.table('event_images').delete().eq('id', image_id).execute()
    return {"status": "deleted"}

# Upcoming event endpoints
@api_router.get("/upcoming-event")
async def get_upcoming_event():
    rows = fetch_rows('upcoming_events', empty_default=[], transform=lambda query: query.limit(1))
    if rows:
        return rows[0]
    return None

@api_router.post("/admin/upcoming-event", response_model=UpcomingEvent)
async def create_upcoming_event(event: UpcomingEvent, payload: dict = Depends(verify_token)):
    # Delete existing upcoming event
    supabase.table('upcoming_events').delete().neq('id', '').execute()
    
    event_dict = event.model_dump()
    event_dict['id'] = str(uuid.uuid4())
    response = supabase.table('upcoming_events').insert(event_dict).execute()
    return response.data[0]

@api_router.put("/admin/upcoming-event/{event_id}", response_model=UpcomingEvent)
async def update_upcoming_event(event_id: str, event: UpcomingEvent, payload: dict = Depends(verify_token)):
    event_dict = event.model_dump()
    event_dict.pop('id', None)
    response = supabase.table('upcoming_events').update(event_dict).eq('id', event_id).execute()
    return response.data[0]


# Gallery endpoints
@api_router.get("/gallery")
async def get_gallery():
    return fetch_rows('gallery_rows', transform=lambda query: query.order('row_number').order('position'))

@api_router.post("/admin/gallery", response_model=GalleryRow)
async def add_gallery_image(image: GalleryRow, payload: dict = Depends(verify_token)):
    image_dict = image.model_dump()
    image_dict['id'] = str(uuid.uuid4())
    response = supabase.table('gallery_rows').insert(image_dict).execute()
    return response.data[0]

@api_router.put("/admin/gallery/{image_id}", response_model=GalleryRow)
async def update_gallery_image(image_id: str, image: GalleryRow, payload: dict = Depends(verify_token)):
    image_dict = image.model_dump()
    image_dict.pop('id', None)
    response = supabase.table('gallery_rows').update(image_dict).eq('id', image_id).execute()
    return response.data[0]

@api_router.delete("/admin/gallery/{image_id}")
async def delete_gallery_image(image_id: str, payload: dict = Depends(verify_token)):
    supabase.table('gallery_rows').delete().eq('id', image_id).execute()
    return {"status": "deleted"}

# Teaser endpoints
@api_router.get("/teaser")
async def get_teaser():
    rows = fetch_rows(
        'teaser_content',
        empty_default=[],
        transform=lambda query: query.eq('is_active', True).limit(1),
    )
    if rows:
        return rows[0]
    return None

@api_router.post("/admin/teaser", response_model=TeaserContent)
async def create_teaser(teaser: TeaserContent, payload: dict = Depends(verify_token)):
    # Deactivate all existing teasers
    supabase.table('teaser_content').update({'is_active': False}).neq('id', '').execute()
    
    teaser_dict = teaser.model_dump()
    teaser_dict['id'] = str(uuid.uuid4())
    response = supabase.table('teaser_content').insert(teaser_dict).execute()
    return response.data[0]

@api_router.put("/admin/teaser/{teaser_id}", response_model=TeaserContent)
async def update_teaser(teaser_id: str, teaser: TeaserContent, payload: dict = Depends(verify_token)):
    teaser_dict = teaser.model_dump()
    teaser_dict.pop('id', None)
    response = supabase.table('teaser_content').update(teaser_dict).eq('id', teaser_id).execute()
    return response.data[0]

# Seat-count synchronization helpers (single source of truth: registrations table)
_event_registration_locks = defaultdict(asyncio.Lock)


def get_event_registration_count(event_id: str) -> int:
    res = supabase.table("registrations").select("id", count="exact", head=True).eq("event_id", event_id).execute()
    return res.count or 0


def sync_event_seats_filled(event_id: str) -> int:
    actual_count = get_event_registration_count(event_id)
    supabase.table("active_events").update({"seats_filled": actual_count}).eq("id", event_id).execute()
    return actual_count


# Active events endpoints (for registration)
@api_router.get("/active-events")
async def get_active_events():
    events = fetch_rows('active_events', transform=lambda query: query.eq('is_active', True))
    if not events:
        return events

    event_ids = [ev['id'] for ev in events if ev.get('id')]
    counts_by_event = {eid: 0 for eid in event_ids}
    if event_ids:
        regs = supabase.table('registrations').select('event_id').in_('event_id', event_ids).execute()
        for row in regs.data or []:
            eid = row.get('event_id')
            if eid in counts_by_event:
                counts_by_event[eid] += 1

    for ev in events:
        eid = ev.get('id')
        if eid in counts_by_event:
            actual_count = counts_by_event[eid]
            if ev.get('seats_filled') != actual_count:
                supabase.table('active_events').update({'seats_filled': actual_count}).eq('id', eid).execute()
            ev['seats_filled'] = actual_count

    return events

@api_router.get("/active-events/{event_id}")
async def get_active_event(event_id: str):
    response = supabase.table('active_events').select("*").eq('id', event_id).execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Event not found")
    event = response.data[0]
    actual_count = get_event_registration_count(event_id)
    if event.get('seats_filled') != actual_count:
        supabase.table('active_events').update({'seats_filled': actual_count}).eq('id', event_id).execute()
    event['seats_filled'] = actual_count
    return event

# File upload endpoint
@api_router.post("/admin/upload")
async def upload_file(
    file: UploadFile = File(...),
    folder: str = Form("general"),
    payload: dict = Depends(verify_token)
):
    try:
        file_ext = file.filename.split('.')[-1]
        file_name = f"{folder}/{uuid.uuid4()}.{file_ext}"
        
        file_content = await file.read()
        response = supabase.storage.from_('tedx-assets').upload(
            file_name,
            file_content,
            {"content-type": file.content_type}
        )
        
        public_url = supabase.storage.from_('tedx-assets').get_public_url(file_name)
        return {"url": public_url, "path": file_name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Registration helper functions
UID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def generate_registration_uid() -> str:
    suffix = "".join(secrets.choice(UID_ALPHABET) for _ in range(6))
    return f"TEDX-2026-{suffix}"


def generate_qr_png_bytes(payload: dict) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=14,
        border=4,
    )
    qr.add_data(json.dumps(payload, separators=(",", ":")))
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


# Registration submission endpoint
@api_router.post("/register")
async def submit_registration(registration: dict):
    uploaded_qr_path = None
    try:
        event_id = (registration.get("event_id") or "").strip()
        if not event_id:
            raise HTTPException(status_code=400, detail="Event ID is required.")

        # Validate participant category and fields before acquiring the event lock
        category = (registration.get("participant_category") or "amity").strip().lower()
        if category not in ("amity", "external"):
            raise HTTPException(status_code=400, detail="Invalid participant category.")

        name = (registration.get("name") or "").strip()
        email = (registration.get("email") or "").strip().lower()
        contact_number = (registration.get("contact_number") or "").strip()

        if not name or not email or not contact_number:
            raise HTTPException(status_code=400, detail="Full Name, Email, and Contact Number are required.")
        if not EMAIL_REGEX.match(email):
            raise HTTPException(status_code=400, detail="Please enter a valid email address.")

        if category == "amity":
            enrollment_number = (registration.get("enrollment_number") or "").strip()
            dob = (registration.get("dob") or "").strip()
            course = (registration.get("course") or "").strip()
            school = (registration.get("school") or "").strip()
            if not all([enrollment_number, dob, course, school]):
                raise HTTPException(
                    status_code=400,
                    detail="Enrollment Number, Date of Birth, Course, and School are required for Amity students.",
                )
            organization = None
        else:
            organization = (registration.get("organization") or "").strip()
            if not organization:
                raise HTTPException(
                    status_code=400,
                    detail="Organization / Institution is required for External participants.",
                )
            enrollment_number = None
            dob = None
            course = None
            school = None

        async with _event_registration_locks[event_id]:
            # Fetch active event and check actual capacity from registrations table
            event_res = supabase.table("active_events").select("*").eq("id", event_id).eq("is_active", True).execute()
            if not event_res.data:
                raise HTTPException(status_code=404, detail="Active event not found.")
            event = event_res.data[0]

            total_seats = event.get("total_seats") or 0
            current_count = get_event_registration_count(event_id)
            if total_seats > 0 and current_count >= total_seats:
                raise HTTPException(status_code=400, detail="Registration is closed because this event is full.")

            # Prevent duplicate registration for the same event & email
            existing_email = (
                supabase.table("registrations")
                .select("id, uid")
                .eq("event_id", event_id)
                .ilike("email", email)
                .execute()
            )
            if existing_email.data:
                raise HTTPException(
                    status_code=409,
                    detail="This email address is already registered for this event.",
                )

            # Payment receipt check (preserved for both categories when paid)
            payment_receipt_url = (registration.get("payment_receipt_url") or "").strip()
            is_paid = bool(event.get("is_paid"))
            payable_amount = str(event.get("fee_amount") or "").strip() if is_paid else "Free"

            if is_paid and not payment_receipt_url:
                raise HTTPException(status_code=400, detail="Payment receipt URL is required for paid events.")

            payment_hash = None
            if payment_receipt_url:
                payment_hash = hashlib.md5(payment_receipt_url.encode()).hexdigest()
                existing_receipt = (
                    supabase.table("registrations")
                    .select("id")
                    .eq("payment_receipt_hash", payment_hash)
                    .execute()
                )
                if existing_receipt.data:
                    raise HTTPException(status_code=400, detail="This payment receipt has already been used.")

            # Generate unique UID, secure ticket token, and QR code with retry on rare collision
            inserted_record = None
            last_error = None
            for _ in range(5):
                uid = generate_registration_uid()
                ticket_token = secrets.token_urlsafe(24)
                qr_path = f"qr-tickets/{uid}.png"

                qr_payload = {
                    "uid": uid,
                    "token": ticket_token,
                    "event_id": event_id,
                }
                qr_bytes = generate_qr_png_bytes(qr_payload)

                supabase.storage.from_("tedx-assets").upload(
                    qr_path,
                    qr_bytes,
                    {"content-type": "image/png", "upsert": "false"},
                )
                uploaded_qr_path = qr_path
                qr_ticket_url = supabase.storage.from_("tedx-assets").get_public_url(qr_path)

                reg_dict = {
                    "id": str(uuid.uuid4()),
                    "event_id": event_id,
                    "participant_category": category,
                    "uid": uid,
                    "ticket_token": ticket_token,
                    "qr_ticket_url": qr_ticket_url,
                    "qr_ticket_path": qr_path,
                    "payable_amount": payable_amount,
                    "name": name,
                    "enrollment_number": enrollment_number,
                    "dob": dob,
                    "contact_number": contact_number,
                    "email": email,
                    "course": course,
                    "school": school,
                    "organization": organization,
                    "selected_sessions": registration.get("selected_sessions", []),
                    "payment_receipt_url": payment_receipt_url,
                    "payment_receipt_hash": payment_hash,
                    "status": "pending",
                }

                try:
                    response = supabase.table("registrations").insert(reg_dict).execute()
                    if response.data:
                        inserted_record = response.data[0]
                        break
                except Exception as insert_err:
                    last_error = insert_err
                    # Clean up uploaded QR before retrying or failing
                    try:
                        supabase.storage.from_("tedx-assets").remove([qr_path])
                    except Exception:
                        pass
                    uploaded_qr_path = None
                    err_str = str(insert_err).lower()
                    if "registrations_uid_unique" in err_str or "registrations_ticket_token_unique" in err_str:
                        continue
                    raise

            if not inserted_record:
                raise HTTPException(status_code=500, detail=f"Failed to save registration: {last_error}")

            # Cross-worker safety check: verify this registration is within total_seats
            if total_seats > 0:
                allowed_rows = (
                    supabase.table("registrations")
                    .select("id")
                    .eq("event_id", event_id)
                    .order("created_at", desc=False)
                    .order("id", desc=False)
                    .limit(total_seats)
                    .execute()
                )
                allowed_ids = {row["id"] for row in (allowed_rows.data or [])}
                if inserted_record["id"] not in allowed_ids:
                    supabase.table("registrations").delete().eq("id", inserted_record["id"]).execute()
                    if uploaded_qr_path:
                        try:
                            supabase.storage.from_("tedx-assets").remove([uploaded_qr_path])
                        except Exception:
                            pass
                        uploaded_qr_path = None
                    sync_event_seats_filled(event_id)
                    raise HTTPException(status_code=400, detail="Registration is closed because this event is full.")

            # Sync seats_filled from actual registrations count
            sync_event_seats_filled(event_id)

        # Update session seats if sessions selected
        for session_id in registration.get("selected_sessions", []):
            session = supabase.table("event_sessions").select("seats_filled").eq("id", session_id).execute()
            if session.data:
                new_count = (session.data[0]["seats_filled"] or 0) + 1
                supabase.table("event_sessions").update({"seats_filled": new_count}).eq("id", session_id).execute()

        return {
            "status": "success",
            "registration_id": inserted_record["id"],
            "uid": inserted_record["uid"],
            "ticket_token": inserted_record["ticket_token"],
            "qr_ticket_url": inserted_record["qr_ticket_url"],
            "qr_ticket_path": inserted_record["qr_ticket_path"],
            "participant_category": inserted_record["participant_category"],
            "name": inserted_record["name"],
            "email": inserted_record["email"],
            "payable_amount": inserted_record.get("payable_amount"),
            "created_at": inserted_record.get("created_at"),
            "event": {
                "id": event["id"],
                "title": event.get("title"),
                "theme": event.get("theme"),
                "event_date": event.get("event_date"),
                "venue": event.get("venue"),
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        if uploaded_qr_path:
            try:
                supabase.storage.from_("tedx-assets").remove([uploaded_qr_path])
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=str(e))


# Ticket retrieval endpoint (for ticket lookup / email distribution integration)
@api_router.get("/registrations/{uid}/ticket")
async def get_registration_ticket(uid: str):
    response = (
        supabase.table("registrations")
        .select("id, uid, event_id, participant_category, name, email, organization, payable_amount, qr_ticket_url, qr_ticket_path, ticket_token, status, created_at")
        .eq("uid", uid)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return response.data[0]

# Admin - Get all registrations
@api_router.get("/admin/registrations")
async def get_registrations(payload: dict = Depends(verify_token)):
    response = supabase.table('registrations').select("*").order('created_at', desc=True).execute()
    return response.data


# Recruitment endpoints
@api_router.get("/recruitment-config")
async def get_recruitment_config():
    rows = fetch_rows(
        'recruitment_config',
        empty_default=[],
        transform=lambda query: query.eq('is_active', True).limit(1),
    )
    if rows:
        return rows[0]
    return {"is_active": False}

@api_router.get("/recruitment-roles")
async def get_recruitment_roles():
    return fetch_rows('recruitment_roles', transform=lambda query: query.eq('is_available', True))

@api_router.post("/recruitment/apply")
async def submit_recruitment(application: dict):
    try:
        app_dict = {
            'id': str(uuid.uuid4()),
            **application,
            'status': 'pending'
        }
        response = supabase.table('recruitment_submissions').insert(app_dict).execute()
        
        # Update submissions count
        config = supabase.table('recruitment_config').select('submissions_count').eq('is_active', True).limit(1).execute()
        if config.data:
            new_count = config.data[0]['submissions_count'] + 1
            supabase.table('recruitment_config').update({'submissions_count': new_count}).eq('is_active', True).execute()
        
        return {"status": "success", "application_id": response.data[0]['id']}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/admin/recruitment/submissions")
async def get_recruitment_submissions(payload: dict = Depends(verify_token)):
    response = supabase.table('recruitment_submissions').select("*").order('created_at', desc=True).execute()
    return response.data

@api_router.delete("/admin/recruitment/submissions/{submission_id}")
async def delete_recruitment_submission(submission_id: str, payload: dict = Depends(verify_token)):
    supabase.table('recruitment_submissions').delete().eq('id', submission_id).execute()
    return {"status": "deleted"}

@api_router.delete("/admin/registrations/{registration_id}")
async def delete_registration(registration_id: str, payload: dict = Depends(verify_token)):
    # Fetch registration first so we know its event_id and selected_sessions
    reg = supabase.table('registrations').select("*").eq('id', registration_id).execute()
    if not reg.data:
        raise HTTPException(status_code=404, detail="Registration not found")

    registration = reg.data[0]
    event_id = registration.get('event_id')

    # Delete the registration first; only sync seat counts after delete succeeds
    supabase.table('registrations').delete().eq('id', registration_id).execute()

    if event_id:
        async with _event_registration_locks[event_id]:
            sync_event_seats_filled(event_id)

    # Update session seats
    for session_id in registration.get('selected_sessions') or []:
        session = supabase.table('event_sessions').select('seats_filled').eq('id', session_id).execute()
        if session.data:
            new_count = max(0, (session.data[0]['seats_filled'] or 0) - 1)
            supabase.table('event_sessions').update({'seats_filled': new_count}).eq('id', session_id).execute()

    return {"status": "deleted"}

# Admin - Manage active events
@api_router.post("/admin/active-events")
async def create_active_event(event: ActiveEvent, payload: dict = Depends(verify_token)):
    event_dict = event.model_dump()
    event_dict['id'] = str(uuid.uuid4())
    response = supabase.table('active_events').insert(event_dict).execute()
    return response.data[0]

@api_router.put("/admin/active-events/{event_id}")
async def update_active_event(event_id: str, event: ActiveEvent, payload: dict = Depends(verify_token)):
    event_dict = event.model_dump()
    event_dict.pop('id', None)
    response = supabase.table('active_events').update(event_dict).eq('id', event_id).execute()
    return response.data[0]

@api_router.delete("/admin/active-events/{event_id}")
async def delete_active_event(event_id: str, payload: dict = Depends(verify_token)):
    supabase.table('active_events').delete().eq('id', event_id).execute()
    return {"status": "deleted"}

# Event sessions management
@api_router.get("/events/{event_id}/sessions")
async def get_event_sessions(event_id: str):
    response = supabase.table('event_sessions').select("*").eq('event_id', event_id).execute()
    return response.data

@api_router.post("/admin/events/{event_id}/sessions")
async def create_session(event_id: str, session: dict, payload: dict = Depends(verify_token)):
    session['id'] = str(uuid.uuid4())
    session['event_id'] = event_id
    response = supabase.table('event_sessions').insert(session).execute()
    return response.data[0]

@api_router.delete("/admin/sessions/{session_id}")
async def delete_session(session_id: str, payload: dict = Depends(verify_token)):
    supabase.table('event_sessions').delete().eq('id', session_id).execute()
    return {"status": "deleted"}


# Health check
@api_router.get("/")
async def root():
    return {"message": "TEDx API is running", "status": "healthy"}

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def parse_cors_origins() -> list[str]:
    raw_origins = os.environ.get("CORS_ORIGINS", "")
    origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

    if origins:
        return origins

    return [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]


def fetch_rows(table: str, *, empty_default=None, transform=None):
    try:
        query = supabase.table(table).select("*")
        if transform:
            query = transform(query)
        response = query.execute()
        return response.data or (empty_default if empty_default is not None else [])
    except Exception as exc:
        logger.exception("Failed to fetch data from %s", table, exc_info=exc)
        return empty_default if empty_default is not None else []


# Include router
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=parse_cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
)
