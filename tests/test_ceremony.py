from datetime import datetime, timedelta, timezone

from backend.ceremony import visibility_snapshot


def test_ceremony_plan_reveals_sections_in_order_and_preserves_normal_site():
    now = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    events = {'section': 'events', 'mode': 'scheduled', 'reveal_at': (now + timedelta(minutes=1)).isoformat()}
    team = {'section': 'team', 'mode': 'hidden', 'reveal_at': None}
    assert all(section['visible'] for section in visibility_snapshot([events, team], now)['sections'].values())

    ceremony = {'section': 'ceremony', 'mode': 'visible', 'reveal_at': None}
    opening = visibility_snapshot([ceremony, events, team], now)['sections']
    assert not any(section['visible'] for section in opening.values())

    revealed = visibility_snapshot([ceremony, events, team], now + timedelta(minutes=1))['sections']
    assert revealed['events']['visible']
    assert not revealed['team']['visible']
    team['mode'] = 'visible'
    assert visibility_snapshot([ceremony, events, team], now)['sections']['team']['visible']
