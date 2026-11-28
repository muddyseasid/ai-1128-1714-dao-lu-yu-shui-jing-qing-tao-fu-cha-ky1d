import json
from datetime import datetime, timezone

from .contracts import PublishError, RoadPermitBookEntry, StalePlan
from .export import canonical, digest
from .storage import RoadPermitBook, version

HEAD = 'version, document, issued_at, operator, budget, item_count'


def active_gully_inspections(road_permit_book: RoadPermitBook):
    with road_permit_book.connection() as database:
        return version(database)


def road_permit_book_history(road_permit_book: RoadPermitBook, limit=30, before=None):
    if not 1 <= limit <= 100 or (before is not None and before < 1):
        raise PublishError('invalid_history_window')
    with road_permit_book.connection() as database:
        if before is None:
            rows = database.execute(f'SELECT {HEAD} FROM signed_entries ORDER BY version DESC LIMIT ?', (limit,)).fetchall()
        else:
            rows = database.execute(f'SELECT {HEAD} FROM signed_entries WHERE version < ? ORDER BY version DESC LIMIT ?',
                                    (before, limit)).fetchall()
    return [RoadPermitBookEntry(**dict(record)).present() for record in rows]


def read_road_permit_book(road_permit_book: RoadPermitBook, requested):
    with road_permit_book.connection() as database:
        row = database.execute("""SELECT version, signed_entries.document, issued_at, operator,
                                 budget, item_count, signed_documents.body FROM signed_entries
                                 JOIN signed_documents USING (document) WHERE version = ?""", (requested,)).fetchone()
    if row is None:
        return None
    metadata = dict(row)
    document = json.loads(metadata.pop('body'))
    return {'release': RoadPermitBookEntry(**metadata).present(), 'plan': document}


def sign_sweep_schedule(road_permit_book: RoadPermitBook, sweep_schedule, claimed_digest, expected_version, operator):
    operator = operator.strip()
    if not operator or len(operator) > 40 or not operator.isprintable():
        raise PublishError('invalid_operator')
    fingerprint = digest(sweep_schedule)
    if claimed_digest != fingerprint:
        raise StalePlan('plan_changed')
    scheduled = sum(row['status'] == 'scheduled' for row in sweep_schedule['rows'])
    if scheduled == 0:
        raise PublishError('nothing_to_publish')
    body = canonical(sweep_schedule)
    with road_permit_book.transaction() as database:
        existing = database.execute(f'SELECT {HEAD} FROM signed_entries WHERE document = ?', (fingerprint,)).fetchone()
        if existing:
            return RoadPermitBookEntry(**dict(existing), replay=True).present()
        latest = version(database)
        if latest != expected_version:
            raise StalePlan('register_changed')
        road_permit_book_entry = RoadPermitBookEntry(latest + 1, fingerprint, datetime.now(timezone.utc).isoformat(), operator, sweep_schedule['budget'], scheduled)
        database.execute('INSERT INTO signed_documents (document, body) VALUES (?, ?)', (fingerprint, body))
        database.execute(f'INSERT INTO signed_entries ({HEAD}) VALUES (?, ?, ?, ?, ?, ?)',
                         (road_permit_book_entry.version, fingerprint, road_permit_book_entry.issued_at, operator, sweep_schedule['budget'], scheduled))
    return road_permit_book_entry.present()


def compare_road_permit_book_entries(road_permit_book, left_version, right_version):
    from .export import compare_plans
    left, right = read_road_permit_book(road_permit_book, left_version), read_road_permit_book(road_permit_book, right_version)
    if left is None or right is None:
        return None
    return {'from': left['release'], 'to': right['release'], 'changed': compare_plans(left['plan'], right['plan'])}


def summarize_road_permit_book(road_permit_book, version_number):
    from .export import road_permit_book_signed_summary
    data = read_road_permit_book(road_permit_book, version_number)
    return None if data is None else road_permit_book_signed_summary(data['release'], data['plan'])
