"""Refresh only official DMP schedules, preserving confirmed dates on outages."""
import json
import os
import sqlite3
import shutil
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from db.load_calendar_to_db import ensure_table, archive_calendar, retain_confirmed_schedule, normalize
from fetch_boe_calendar import build_results, fetch_dmp_date


def refresh_schedule(database, fetch=None):
    result = (fetch or fetch_dmp_date)()
    if not result or not result.get('date'):
        return {'status': 'retained', 'warning': 'No new official DMP schedule; preserving the last confirmed publication.'}
    records = [row for row in build_results({'DMP': result}) if row['family'] == 'DMP']
    assert len(records) == 6
    with closing(sqlite3.connect(database, timeout=30)) as connection, connection:
        connection.row_factory = sqlite3.Row
        ensure_table(connection)
        archive_calendar(connection)
        for row in records:
            incoming = normalize({**row, 'metric_id': row['metric'], 'source': 'BoE'})
            prior = connection.execute('SELECT * FROM calendar WHERE metric_id=?', (row['metric'],)).fetchone()
            if prior:
                incoming = retain_confirmed_schedule(incoming, dict(prior))
            connection.execute('''INSERT INTO calendar
                (metric_id,metric,source,family,next_release_date,next_release_at,status,
                 official_source,official_evidence,release_time_kind,updated_at)
                VALUES(?,?,'BoE','DMP',?,?,?,?,?,?,?)
                ON CONFLICT(metric_id) DO UPDATE SET
                  next_release_date=excluded.next_release_date,next_release_at=excluded.next_release_at,
                  status=excluded.status,official_source=excluded.official_source,
                  official_evidence=excluded.official_evidence,release_time_kind=excluded.release_time_kind,
                  updated_at=excluded.updated_at''',
                (row['metric'],row['metric'],incoming['next_release_date'],incoming['next_release_at'],incoming['status'],
                 incoming['official_source'],incoming['official_evidence'],incoming['release_time_kind'],
                 datetime.now(timezone.utc).isoformat()))
        archive_calendar(connection)
        saved = connection.execute("SELECT next_release_at,release_time_kind,official_source FROM calendar WHERE metric_id=?", (records[0]['metric'],)).fetchone()
    return {'status': 'refreshed', 'metrics': len(records), 'scheduledAt': saved[0],
            'timeKind': saved[1], 'source': saved[2]}


if __name__ == '__main__':
    database = Path(os.environ.get('CALENDAR_DB_PATH', Path(__file__).with_name('economic_calendar.db')))
    seed = Path(__file__).with_name('economic_calendar.db')
    if not database.exists() and database.resolve() != seed.resolve() and seed.exists():
        database.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(seed, database)
    print(json.dumps(refresh_schedule(database)))
