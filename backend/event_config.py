"""Backward-compatible event configuration normalization and server-side validation."""
import copy
import re
from datetime import datetime
from urllib.parse import urlparse

from fastapi import HTTPException

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
ALLOWED_ICONS = {"utensils", "gift", "ticket", "sparkles", "star", "check", "music", "coffee", "award", "heart"}
ALLOWED_WAITING_THEMES = {"tedx-dark", "crimson-pulse", "minimal-black"}

DEFAULT_EVENT_CONFIG = {
    "public_visible": True,
    "registration_open": True,
    "registration_opens": "",
    "registration_closes": "",
    "categories": {
        "amity": {"enabled": True},
        "external": {"enabled": True},
    },
    "benefits": [
        {
            "title": "Free Lunch",
            "description": "Complimentary meal provided during the event",
            "icon": "utensils",
        },
        {
            "title": "Complimentary Goodies",
            "description": "Exclusive event merchandise & takeaways",
            "icon": "gift",
        },
    ],
    "ticket": {
        "heading": "Official Event Pass",
        "subtitle": "",
        "primary_color": "#E62B1E",
        "secondary_color": "#0A0A0A",
        "background_color": "#FFFFFF",
        "logo_url": "",
        "admission_note": "Present this QR pass at the entry gate with your original, unmasked Aadhaar card.",
    },
    "waiting_screen": {
        "message": "Securing your TEDx seat...",
        "theme": "tedx-dark",
        "success_message": "Save your unique registration pass below for event-day check-in.",
    },
    "form": {
        "fields": {
            "name": {"enabled": True, "label": "Full Name", "mandatory": True},
            "email": {"enabled": True, "label": "Email Address", "mandatory": True},
            "contact_number": {"enabled": True, "label": "Mobile Number", "mandatory": True},
            "aadhaar_number": {"enabled": True, "label": "Aadhaar Number (12 digits)", "mandatory": True},
            "dob_amity": {"enabled": True, "label": "Date of Birth", "mandatory": False},
            "dob_external": {"enabled": True, "label": "Date of Birth", "mandatory": True},
            "enrollment_number": {"enabled": True, "label": "Enrollment Number", "mandatory": True},
            "course": {"enabled": True, "label": "Course", "mandatory": True},
            "school": {"enabled": True, "label": "School", "mandatory": True},
            "organization": {"enabled": True, "label": "Institution / Organization", "mandatory": True},
        }
    },
}

MANDATORY_FORM_FIELDS = {
    "name",
    "email",
    "contact_number",
    "aadhaar_number",
    "dob_external",
    "enrollment_number",
    "course",
    "school",
    "organization",
}


def _safe_url(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > 1000:
        raise HTTPException(status_code=400, detail=f"{field_name} URL is too long.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise HTTPException(status_code=400, detail=f"{field_name} must be a valid http or https URL.")
    return cleaned


def _safe_color(value: str, field_name: str, default: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return default
    if not HEX_COLOR_RE.fullmatch(cleaned):
        raise HTTPException(status_code=400, detail=f"{field_name} must be a 6-digit hex color (e.g. #E62B1E).")
    return cleaned.upper()


def _safe_iso_datetime(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    try:
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field_name} must be a valid ISO date/time.")
    return cleaned


def normalize_event_config(raw_config) -> dict:
    """Merge a stored or missing event_config with safe defaults without raising."""
    config = copy.deepcopy(DEFAULT_EVENT_CONFIG)
    if not isinstance(raw_config, dict):
        return config

    if isinstance(raw_config.get("public_visible"), bool):
        config["public_visible"] = raw_config["public_visible"]
    if isinstance(raw_config.get("registration_open"), bool):
        config["registration_open"] = raw_config["registration_open"]
    if isinstance(raw_config.get("registration_opens"), str):
        config["registration_opens"] = raw_config["registration_opens"].strip()
    if isinstance(raw_config.get("registration_closes"), str):
        config["registration_closes"] = raw_config["registration_closes"].strip()

    raw_cats = raw_config.get("categories")
    if isinstance(raw_cats, dict):
        for cat in ("amity", "external"):
            if isinstance(raw_cats.get(cat), dict) and isinstance(raw_cats[cat].get("enabled"), bool):
                config["categories"][cat]["enabled"] = raw_cats[cat]["enabled"]

    raw_benefits = raw_config.get("benefits")
    if isinstance(raw_benefits, list):
        sanitized = []
        for item in raw_benefits[:20]:
            if isinstance(item, dict) and str(item.get("title", "")).strip():
                icon = str(item.get("icon", "gift")).strip().lower()
                sanitized.append({
                    "title": str(item["title"]).strip()[:120],
                    "description": str(item.get("description", "")).strip()[:240],
                    "icon": icon if icon in ALLOWED_ICONS else "gift",
                })
        config["benefits"] = sanitized

    raw_ticket = raw_config.get("ticket")
    if isinstance(raw_ticket, dict):
        for key in ("heading", "subtitle", "admission_note"):
            if isinstance(raw_ticket.get(key), str):
                config["ticket"][key] = raw_ticket[key].strip()[:240]
        for key in ("primary_color", "secondary_color", "background_color"):
            val = raw_ticket.get(key)
            if isinstance(val, str) and HEX_COLOR_RE.fullmatch(val.strip()):
                config["ticket"][key] = val.strip().upper()
        logo = raw_ticket.get("logo_url")
        if isinstance(logo, str):
            parsed = urlparse(logo.strip())
            config["ticket"]["logo_url"] = logo.strip() if parsed.scheme in ("https", "http") and parsed.netloc else ""

    raw_wait = raw_config.get("waiting_screen")
    if isinstance(raw_wait, dict):
        if isinstance(raw_wait.get("message"), str) and raw_wait["message"].strip():
            config["waiting_screen"]["message"] = raw_wait["message"].strip()[:200]
        if isinstance(raw_wait.get("success_message"), str) and raw_wait["success_message"].strip():
            config["waiting_screen"]["success_message"] = raw_wait["success_message"].strip()[:300]
        theme = str(raw_wait.get("theme", "")).strip().lower()
        if theme in ALLOWED_WAITING_THEMES:
            config["waiting_screen"]["theme"] = theme

    raw_fields = (raw_config.get("form") or {}).get("fields") if isinstance(raw_config.get("form"), dict) else None
    if isinstance(raw_fields, dict):
        for key, default_meta in config["form"]["fields"].items():
            incoming = raw_fields.get(key)
            if not isinstance(incoming, dict):
                continue
            label = incoming.get("label")
            if isinstance(label, str) and label.strip():
                default_meta["label"] = label.strip()[:80]
            if key not in MANDATORY_FORM_FIELDS and isinstance(incoming.get("enabled"), bool):
                default_meta["enabled"] = incoming["enabled"]
            default_meta["mandatory"] = key in MANDATORY_FORM_FIELDS

    return config


def validate_event_config_update(raw_config) -> dict:
    """Strictly validate an admin-submitted event_config payload."""
    if not isinstance(raw_config, dict):
        raise HTTPException(status_code=400, detail="event_config must be a JSON object.")

    merged = copy.deepcopy(DEFAULT_EVENT_CONFIG)

    if "public_visible" in raw_config:
        if not isinstance(raw_config["public_visible"], bool):
            raise HTTPException(status_code=400, detail="public_visible must be a boolean.")
        merged["public_visible"] = raw_config["public_visible"]

    if "registration_open" in raw_config:
        if not isinstance(raw_config["registration_open"], bool):
            raise HTTPException(status_code=400, detail="registration_open must be a boolean.")
        merged["registration_open"] = raw_config["registration_open"]

    opens = _safe_iso_datetime(raw_config.get("registration_opens", ""), "registration_opens")
    closes = _safe_iso_datetime(raw_config.get("registration_closes", ""), "registration_closes")
    if opens and closes:
        dt_open = datetime.fromisoformat(opens.replace("Z", "+00:00"))
        dt_close = datetime.fromisoformat(closes.replace("Z", "+00:00"))
        if dt_close <= dt_open:
            raise HTTPException(status_code=400, detail="Registration closing date must be after opening date.")
    merged["registration_opens"] = opens
    merged["registration_closes"] = closes

    if "categories" in raw_config:
        raw_cats = raw_config["categories"]
        if not isinstance(raw_cats, dict):
            raise HTTPException(status_code=400, detail="categories must be an object.")
        for cat in ("amity", "external"):
            if cat in raw_cats:
                val = raw_cats[cat]
                if not isinstance(val, dict) or not isinstance(val.get("enabled"), bool):
                    raise HTTPException(status_code=400, detail=f"categories.{cat}.enabled must be a boolean.")
                merged["categories"][cat]["enabled"] = val["enabled"]
        if merged["registration_open"] and not (merged["categories"]["amity"]["enabled"] or merged["categories"]["external"]["enabled"]):
            raise HTTPException(status_code=400, detail="At least one participant category must remain enabled while registration is open.")

    if "benefits" in raw_config:
        raw_benefits = raw_config["benefits"]
        if not isinstance(raw_benefits, list) or len(raw_benefits) > 20:
            raise HTTPException(status_code=400, detail="benefits must be a list of up to 20 items.")
        benefits = []
        for idx, item in enumerate(raw_benefits):
            if not isinstance(item, dict):
                raise HTTPException(status_code=400, detail=f"Benefit #{idx + 1} must be an object.")
            title = str(item.get("title", "")).strip()
            if not title or len(title) > 120:
                raise HTTPException(status_code=400, detail=f"Benefit #{idx + 1} requires a title (1-120 chars).")
            desc = str(item.get("description", "")).strip()
            if len(desc) > 240:
                raise HTTPException(status_code=400, detail=f"Benefit #{idx + 1} description must be 240 chars or fewer.")
            icon = str(item.get("icon", "gift")).strip().lower()
            if icon not in ALLOWED_ICONS:
                raise HTTPException(status_code=400, detail=f"Benefit #{idx + 1} has an unsupported icon.")
            benefits.append({"title": title, "description": desc, "icon": icon})
        merged["benefits"] = benefits

    if "ticket" in raw_config:
        raw_ticket = raw_config["ticket"]
        if not isinstance(raw_ticket, dict):
            raise HTTPException(status_code=400, detail="ticket config must be an object.")
        heading = str(raw_ticket.get("heading", merged["ticket"]["heading"])).strip()
        if not heading or len(heading) > 80:
            raise HTTPException(status_code=400, detail="Ticket heading must be 1-80 characters.")
        subtitle = str(raw_ticket.get("subtitle", "")).strip()
        if len(subtitle) > 120:
            raise HTTPException(status_code=400, detail="Ticket subtitle must be 120 characters or fewer.")
        admission_note = str(raw_ticket.get("admission_note", merged["ticket"]["admission_note"])).strip()
        if len(admission_note) > 240:
            raise HTTPException(status_code=400, detail="Ticket admission note must be 240 characters or fewer.")
        merged["ticket"] = {
            "heading": heading,
            "subtitle": subtitle,
            "primary_color": _safe_color(raw_ticket.get("primary_color", ""), "Primary color", "#E62B1E"),
            "secondary_color": _safe_color(raw_ticket.get("secondary_color", ""), "Secondary color", "#0A0A0A"),
            "background_color": _safe_color(raw_ticket.get("background_color", ""), "Background color", "#FFFFFF"),
            "logo_url": _safe_url(raw_ticket.get("logo_url", ""), "Ticket logo"),
            "admission_note": admission_note,
        }

    if "waiting_screen" in raw_config:
        raw_wait = raw_config["waiting_screen"]
        if not isinstance(raw_wait, dict):
            raise HTTPException(status_code=400, detail="waiting_screen config must be an object.")
        message = str(raw_wait.get("message", merged["waiting_screen"]["message"])).strip()
        if not message or len(message) > 200:
            raise HTTPException(status_code=400, detail="Waiting message must be 1-200 characters.")
        success_message = str(raw_wait.get("success_message", merged["waiting_screen"]["success_message"])).strip()
        if not success_message or len(success_message) > 300:
            raise HTTPException(status_code=400, detail="Success message must be 1-300 characters.")
        theme = str(raw_wait.get("theme", merged["waiting_screen"]["theme"])).strip().lower()
        if theme not in ALLOWED_WAITING_THEMES:
            raise HTTPException(status_code=400, detail="Unsupported waiting screen theme.")
        merged["waiting_screen"] = {
            "message": message,
            "theme": theme,
            "success_message": success_message,
        }

    if "form" in raw_config:
        raw_form = raw_config["form"]
        if not isinstance(raw_form, dict) or not isinstance(raw_form.get("fields"), dict):
            raise HTTPException(status_code=400, detail="form.fields must be an object.")
        for key, default_meta in merged["form"]["fields"].items():
            incoming = raw_form["fields"].get(key)
            if incoming is None:
                continue
            if not isinstance(incoming, dict):
                raise HTTPException(status_code=400, detail=f"form.fields.{key} must be an object.")
            label = str(incoming.get("label", default_meta["label"])).strip()
            if not label or len(label) > 80:
                raise HTTPException(status_code=400, detail=f"Label for {key} must be 1-80 characters.")
            default_meta["label"] = label
            if key in MANDATORY_FORM_FIELDS:
                if incoming.get("enabled") is False:
                    raise HTTPException(status_code=400, detail=f"Mandatory field '{key}' cannot be disabled.")
                default_meta["enabled"] = True
                default_meta["mandatory"] = True
            else:
                if "enabled" in incoming:
                    if not isinstance(incoming["enabled"], bool):
                        raise HTTPException(status_code=400, detail=f"enabled for '{key}' must be a boolean.")
                    default_meta["enabled"] = incoming["enabled"]
                default_meta["mandatory"] = False

    return merged
