"""Integration tests: FCFS_TEST_DSN must point at an empty disposable PostgreSQL DB."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import pytest

DSN = os.getenv('FCFS_TEST_DSN')
pytestmark = pytest.mark.skipif(not DSN, reason='Set FCFS_TEST_DSN to an empty disposable database')
ROOT = Path(__file__).resolve().parents[1]


def sql(statement):
    result = subprocess.run(['psql', DSN, '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', statement], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


@pytest.fixture(scope='module', autouse=True)
def schema():
    if not DSN:
        return
    sql("DO $$ BEGIN CREATE ROLE anon; EXCEPTION WHEN duplicate_object THEN NULL; END $$; DO $$ BEGIN CREATE ROLE authenticated; EXCEPTION WHEN duplicate_object THEN NULL; END $$; DO $$ BEGIN CREATE ROLE service_role; EXCEPTION WHEN duplicate_object THEN NULL; END $$; CREATE SCHEMA auth; CREATE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql AS $$ SELECT '{}'::jsonb $$;")
    for name in ('supabase_updates.sql', 'supabase_registration_migration.sql'):
        sql((ROOT / 'backend' / name).read_text())
    event('legacy-duplicates', 5, False)
    sql("""INSERT INTO registrations(id,event_id,name,email,contact_number)
           VALUES ('legacy-1','legacy-duplicates','One','legacy@example.com','1234567890'),
                  ('legacy-2','legacy-duplicates','Two','LEGACY@example.com','1234567890')""")
    sql((ROOT / 'backend' / 'fcfs_reservations_migration.sql').read_text())


def test_legacy_duplicates_remain_editable():
    assert sql("UPDATE registrations SET status='confirmed' WHERE id='legacy-1' RETURNING status") == 'confirmed'
    assert sql("UPDATE registrations SET email=email WHERE id='legacy-1' RETURNING id") == 'legacy-1'
    with pytest.raises(RuntimeError, match='duplicate_registration'):
        sql("""INSERT INTO registrations(id,event_id,name,email,contact_number)
               VALUES ('legacy-3','legacy-duplicates','Three','legacy@example.com','1234567890')""")



def join(event, number):
    data = json.dumps({'name':'Demo','email':f'user{number}@example.com','contact_number':'1234567890','participant_category':'external','organization':'Demo','selected_sessions':[]})
    return json.loads(sql(f"SELECT queue_join('{event}', repeat('a',64), 'request-key-0000-{number}', '{data}'::jsonb)"))


def event(name, capacity, paid=True):
    sql(f"INSERT INTO active_events(id,title,theme,event_date,venue,description,total_seats,is_paid,fee_amount) VALUES('{name}','Demo','Demo','2026-12-20','Demo','Demo',{capacity},{str(paid).lower()},'100')")


def test_concurrent_final_seat_and_fifo():
    event('race',1)
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda n:join('race',n), range(12)))
    assert sum(r['state']=='ALLOCATED' for r in results)==1
    assert sum(r['state']=='WAITING' for r in results)==11
    ordered=sorted(results,key=lambda r:r['sequence'])
    assert ordered[0]['state']=='ALLOCATED'
    sql(f"SELECT queue_cancel('{ordered[0]['id']}',repeat('a',64))")
    assert json.loads(sql(f"SELECT queue_status('{ordered[1]['id']}',repeat('a',64))"))['state']=='ALLOCATED'
    assert sql("SELECT queue_used('race')")=='1'


def test_idempotency_and_duplicate_identity():
    event('duplicate',2)
    first=join('duplicate',1)
    assert join('duplicate',1)['id']==first['id']
    with pytest.raises(RuntimeError,match='duplicate_registration'):
        sql("SELECT queue_join('duplicate',repeat('b',64),'different-key-0000','{\"email\":\"user1@example.com\"}')")


def test_payment_holds_and_duplicate_confirmation():
    event('payment',1)
    first=join('payment',1)
    waiting=join('payment',2)
    rid=first['id']
    sql(f"SELECT queue_start_payment('{rid}',repeat('a',64)); UPDATE seat_reservations SET expires_at=now()-interval '1 hour' WHERE id='{rid}'; SELECT queue_sweep('payment')")
    assert sql(f"SELECT state FROM seat_reservations WHERE id='{rid}'")=='PAYMENT_PENDING'
    for _ in range(2):
        sql(f"SELECT queue_resolve_payment('{rid}','cs_test_1','paid','pi_test_1')")
    assert sql("SELECT count(*) FROM registrations WHERE event_id='payment'")=='1'
    assert sql("SELECT queue_used('payment')")=='1'
    with pytest.raises(RuntimeError,match='contradictory_payment_outcome'):
        sql(f"SELECT queue_resolve_payment('{rid}','cs_test_1','expired',NULL)")


def test_expiry_and_free_confirmation():
    event('expiry',1)
    first=join('expiry',1); second=join('expiry',2)
    sql(f"UPDATE seat_reservations SET expires_at=now()-interval '1 minute' WHERE id='{first['id']}'; SELECT queue_sweep('expiry')")
    assert json.loads(sql(f"SELECT queue_status('{second['id']}',repeat('a',64))"))['state']=='ALLOCATED'
    event('free',1,False)
    assert join('free',1)['state']=='CONFIRMED'
    with pytest.raises(RuntimeError,match='sold_out'):
        join('free',2)
    with pytest.raises(RuntimeError,match='capacity_below_claims'):
        sql("UPDATE active_events SET total_seats=0 WHERE id='free'")
