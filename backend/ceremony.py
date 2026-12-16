"""Homepage reveal settings. The server clock determines scheduled visibility."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from postgrest.exceptions import APIError
from pydantic import AwareDatetime, BaseModel

SECTIONS = ('about', 'gallery', 'events', 'speakers', 'registration', 'team', 'sponsors', 'recruitment')


class VisibilityUpdate(BaseModel):
    mode: Literal['hidden', 'visible', 'scheduled']
    reveal_at: AwareDatetime | None = None


def visibility_snapshot(rows, now):
    by_section = {row['section']: row for row in rows}
    enabled = by_section.get('ceremony', {}).get('mode') == 'visible'
    sections = {}
    for section in SECTIONS:
        row = by_section.get(section, {'mode': 'hidden', 'reveal_at': None})
        reveal_at = row['reveal_at']
        revealed = row['mode'] == 'visible' or (
            row['mode'] == 'scheduled' and datetime.fromisoformat(reveal_at) <= now
        )
        sections[section] = {
            'mode': row['mode'],
            'reveal_at': reveal_at,
            'visible': not enabled or revealed,
        }
    return {'enabled': enabled, 'sections': sections}


def make_ceremony_router(db, verify_admin):
    router = APIRouter(prefix='/api')

    def read_settings(response, allow_missing=False):
        response.headers['Cache-Control'] = 'no-store'
        try:
            rows = db.table('ceremony_visibility').select('section,mode,reveal_at').execute().data
        except APIError as exc:
            if allow_missing and exc.code in {'PGRST205', '42P01'}:
                rows = []
            else:
                raise HTTPException(503, 'Ceremony settings are unavailable.') from exc
        return visibility_snapshot(rows, datetime.now(timezone.utc))

    @router.get('/ceremony')
    def public_settings(response: Response):
        settings = read_settings(response, allow_missing=True)
        return {key: value['visible'] for key, value in settings['sections'].items()}

    @router.get('/admin/ceremony', dependencies=[Depends(verify_admin)])
    def admin_settings(response: Response):
        return read_settings(response)

    @router.put('/admin/ceremony/{section}', dependencies=[Depends(verify_admin)])
    def update_section(section: str, setting: VisibilityUpdate, response: Response):
        if section not in (*SECTIONS, 'ceremony'):
            raise HTTPException(404, 'Unknown section.')
        if section == 'ceremony' and setting.mode == 'scheduled':
            raise HTTPException(422, 'Ceremony mode can only be switched on or off.')
        now = datetime.now(timezone.utc)
        if setting.mode == 'scheduled':
            if setting.reveal_at is None or setting.reveal_at <= now:
                raise HTTPException(422, 'Choose a future reveal time.')
        elif setting.reveal_at is not None:
            raise HTTPException(422, 'Only a scheduled reveal takes a time.')
        try:
            db.table('ceremony_visibility').upsert({
                'section': section,
                'mode': setting.mode,
                'reveal_at': setting.reveal_at.isoformat() if setting.reveal_at else None,
            }).execute()
        except APIError as exc:
            raise HTTPException(503, 'Could not save ceremony settings.') from exc
        return read_settings(response)

    return router
