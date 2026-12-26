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

from backend.event_config import normalize_event_config, validate_event_config_update

class ActiveEvent(BaseModel):
    id: Optional[str] = None
    title: str
    theme: str
    event_date: str
    venue: str
    description: str
    is_paid: bool = False
    fee_amount: Optional[str] = None
    amity_fee_amount: Optional[str] = "499"
    external_fee_amount: Optional[str] = "499"
    payment_qr_url: Optional[str] = None
    payment_link: Optional[str] = None
    upi_id: Optional[str] = None
    total_seats: int
    seats_filled: int = 0
    is_active: bool = True
    registration_closes: Optional[str] = None
    event_config: Optional[dict] = None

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
def _configured_fee(event: dict, category: str) -> str:
    raw = (
        event.get('external_fee_amount')
        if category == 'external'
        else event.get('amity_fee_amount')
    )
    if raw is None or not str(raw).strip() or str(raw).strip().lower() == 'free':
        raw = event.get('fee_amount')
    if raw is None or not str(raw).strip() or str(raw).strip().lower() == 'free':
        return '499'
    return str(raw).strip()


def _validate_paid_fee(raw_value: str, label: str) -> str:
    cleaned = re.sub(r'^(₹|INR|Rs\.?)\s*', '', raw_value.strip(), flags=re.IGNORECASE)
    if not re.fullmatch(r'[0-9]+(\.[0-9]{1,2})?', cleaned) or float(cleaned) <= 0:
        raise HTTPException(
            status_code=400,
            detail=f"{label} must be a positive numeric amount (e.g. 499 or 599.50).",
        )
    return raw_value.strip()


def event_availability(event):
    claimed = get_event_registration_count(event['id'])
    holds = supabase.table('seat_reservations').select('id', count='exact', head=True).eq('event_id', event['id']).in_('state', ['ALLOCATED', 'PAYMENT_PENDING']).execute()
    return {
        **event,
        'amity_fee_amount': _configured_fee(event, 'amity'),
        'external_fee_amount': _configured_fee(event, 'external'),
        'event_config': normalize_event_config(event.get('event_config')),
        'seats_filled': claimed,
        'confirmed_seats': claimed,
        'occupied_seats': claimed + (holds.count or 0),
    }

@api_router.get('/active-events')
def get_active_events():
    events = [event_availability(event) for event in fetch_rows('active_events', transform=lambda q: q.eq('is_active', True))]
    return [ev for ev in events if ev['event_config'].get('public_visible', True)]

@api_router.get('/admin/active-events')
def get_admin_active_events(payload: dict = Depends(verify_token)):
    return [event_availability(event) for event in fetch_rows('active_events')]

@api_router.get('/admin/active-events/{event_id}/config')
def get_admin_event_config(event_id: str, payload: dict = Depends(verify_token)):
    rows = supabase.table('active_events').select('*').eq('id', event_id).execute().data
    if not rows:
        raise HTTPException(404, 'Event not found')
    return {'event_id': event_id, 'event_config': normalize_event_config(rows[0].get('event_config'))}

@api_router.put('/admin/active-events/{event_id}/config')
def update_admin_event_config(event_id: str, body: dict, payload: dict = Depends(verify_token)):
    rows = supabase.table('active_events').select('*').eq('id', event_id).execute().data
    if not rows:
        raise HTTPException(404, 'Event not found')
    raw_cfg = body.get('event_config') if isinstance(body, dict) and 'event_config' in body else body
    validated = validate_event_config_update(raw_cfg)
    update_payload = {'event_config': validated}
    if validated.get('registration_closes'):
        update_payload['registration_closes'] = validated['registration_closes']
    try:
        updated = supabase.table('active_events').update(update_payload).eq('id', event_id).execute().data
    except Exception as exc:
        if 'event_config' in str(exc).lower():
            raise HTTPException(
                status_code=503,
                detail="event_config column is not migrated yet. Apply backend/registration_experience_migration.sql on staging first.",
            ) from exc
        raise
    if not updated:
        raise HTTPException(500, 'Could not update event configuration')
    return {'event_id': event_id, 'event_config': normalize_event_config(updated[0].get('event_config'))}

@api_router.get('/active-events/{event_id}')
def get_active_event(event_id: str):
    rows = supabase.table('active_events').select('*').eq('id', event_id).execute().data
    if not rows:
        raise HTTPException(404, 'Event not found')
    return event_availability(rows[0])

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


# Registration and tickets are served through capability-authenticated queue routes.
from backend.reservations import make_router, resolve_category_fee
app.include_router(make_router(supabase))

# Legacy ticket lookup now requires the existing admin identity. Participants use
# their reservation token; a guessable UID must not expose attendee information.
@api_router.get("/registrations/{uid}/ticket")
async def get_registration_ticket(uid: str, payload: dict = Depends(verify_token)):
    rows = supabase.table('registrations').select('*').eq('uid', uid).execute().data
    if not rows:
        raise HTTPException(404, 'Ticket not found')
    return rows[0]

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
def _prepare_active_event_payload(event: ActiveEvent) -> dict:
    event_dict = event.model_dump()
    if event_dict.get('total_seats') is None or int(event_dict['total_seats']) < 1:
        raise HTTPException(status_code=400, detail="Total seats must be at least 1.")
    if event_dict.get('is_paid'):
        amity_raw = (event_dict.get('amity_fee_amount') or '').strip()
        external_raw = (event_dict.get('external_fee_amount') or '').strip()
        legacy_raw = (event_dict.get('fee_amount') or '').strip()
        if not amity_raw or amity_raw.lower() == 'free':
            amity_raw = legacy_raw if legacy_raw and legacy_raw.lower() != 'free' else '499'
        if not external_raw or external_raw.lower() == 'free':
            external_raw = legacy_raw if legacy_raw and legacy_raw.lower() != 'free' else '499'
        event_dict['amity_fee_amount'] = _validate_paid_fee(amity_raw, 'Amity Student Price')
        event_dict['external_fee_amount'] = _validate_paid_fee(external_raw, 'Non-Amity Student Price')
        if not legacy_raw or legacy_raw.lower() == 'free':
            event_dict['fee_amount'] = event_dict['amity_fee_amount']
    if event_dict.get('event_config') is not None:
        event_dict['event_config'] = validate_event_config_update(event_dict['event_config'])
        if event_dict['event_config'].get('registration_closes'):
            event_dict['registration_closes'] = event_dict['event_config']['registration_closes']
    else:
        event_dict.pop('event_config', None)
    return event_dict


def _is_missing_optional_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(col in msg for col in ('amity_fee_amount', 'external_fee_amount', 'event_config'))


@api_router.post("/admin/active-events")
async def create_active_event(event: ActiveEvent, payload: dict = Depends(verify_token)):
    event_dict = _prepare_active_event_payload(event)
    event_dict['id'] = str(uuid.uuid4())
    try:
        response = supabase.table('active_events').insert(event_dict).execute()
    except Exception as exc:
        if _is_missing_optional_column_error(exc):
            for col in ('amity_fee_amount', 'external_fee_amount', 'event_config'):
                if col in str(exc).lower():
                    event_dict.pop(col, None)
            response = supabase.table('active_events').insert(event_dict).execute()
        else:
            raise
    return response.data[0]

@api_router.put("/admin/active-events/{event_id}")
async def update_active_event(event_id: str, event: ActiveEvent, payload: dict = Depends(verify_token)):
    event_dict = _prepare_active_event_payload(event)
    event_dict.pop('id', None)
    confirmed_count = get_event_registration_count(event_id)
    if event_dict['total_seats'] < confirmed_count:
        raise HTTPException(
            status_code=400,
            detail=f"Total seats cannot be reduced below existing confirmed registrations ({confirmed_count}).",
        )
    try:
        response = supabase.table('active_events').update(event_dict).eq('id', event_id).execute()
    except Exception as exc:
        if _is_missing_optional_column_error(exc):
            for col in ('amity_fee_amount', 'external_fee_amount', 'event_config'):
                if col in str(exc).lower():
                    event_dict.pop(col, None)
            response = supabase.table('active_events').update(event_dict).eq('id', event_id).execute()
        else:
            raise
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

# Keep the CRA frontend and API on one origin. Static assets stay behind the gate.
from starlette.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from backend.demo_access import DemoAccessMiddleware

class SPAStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith('api/') or '.' in path.rsplit('/', 1)[-1]:
                raise
            return await super().get_response('index.html', scope)

frontend_build = ROOT_DIR.parent / 'frontend' / 'build'
if frontend_build.is_dir():
    app.mount('/', SPAStaticFiles(directory=frontend_build, html=True), name='frontend')
app.add_middleware(DemoAccessMiddleware)
