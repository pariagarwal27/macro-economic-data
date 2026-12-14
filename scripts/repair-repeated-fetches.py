"""Remove un-staged repeat downloads, retaining a complete audit and backup.

Dry run by default. Explicitly staged and quarterly publications are retained:
an unchanged preliminary/final publication can be a real separate release.
"""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def find_repeated_fetches(db):
    candidates = rows(db, """
      WITH sequenced AS (
        SELECT r.*, lag(id) OVER w AS previous_id,
          lag(value) OVER w AS previous_value, lag(notes) OVER w AS previous_notes
        FROM releases r
        WINDOW w AS (PARTITION BY metric_id,period_date ORDER BY julianday(released_at),id)
      ) SELECT s.*,m.frequency FROM sequenced s JOIN metrics m ON m.id=s.metric_id
      WHERE s.value=s.previous_value AND m.frequency IN ('monthly','weekly')
        AND coalesce(s.notes,'') NOT LIKE '%[release-stage:%'
        AND coalesce(s.previous_notes,'') NOT LIKE '%[release-stage:%'
        AND (s.notes LIKE 'Live %' OR s.notes LIKE '%Official release detected%')
      ORDER BY julianday(s.released_at),s.id
    """)
    return candidates


def first_retained_revision(db, tables, mid, period, first):
    sources = [('releases', 'period_date', 'released_at')]
    if 'metric_release_vintages' in tables:
        sources.append(('metric_release_vintages', 'reference_period', 'vintage_at'))
    if 'source_release_records' in tables:
        sources.append(('source_release_records', 'reference_period', 'released_at'))
    queries, args = [], []
    for table, period_column, time_column in sources:
        queries.append(f'''SELECT value,{time_column} AS released_at FROM {table}
          WHERE metric_id=? AND {period_column}=? AND value<>?
          AND julianday({time_column})>julianday(?)''')
        args.extend((mid, period, first['value'], first['released_at']))
    found = rows(db, 'SELECT * FROM (' + ' UNION ALL '.join(queries) + ') ORDER BY julianday(released_at) LIMIT 1', args)
    return found[0] if found else None


def repair(db, candidates):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    db.execute("""CREATE TABLE IF NOT EXISTS repeat_fetch_repair_audit (
      repaired_at TEXT NOT NULL, release_id INTEGER PRIMARY KEY, original_record TEXT NOT NULL)""")
    repaired_at = datetime.now(timezone.utc).isoformat()
    invalid_ids = {row['id'] for row in candidates}
    affected = {}
    for row in candidates:
        mid, period, timestamp = row['metric_id'], row['period_date'], row['released_at']
        record = {'release': row}
        related = {
            'source_release_records': ('metric_id=? AND reference_period=? AND released_at=?', (mid, period, timestamp)),
            'metric_release_vintages': ('metric_id=? AND reference_period=? AND vintage_at=?', (mid, period, timestamp)),
            'release_dispatch_state': ('release_id=?', (row['id'],)),
            'observations': ('metric_id=? AND date=? AND released_at=?', (mid, period, timestamp)),
            'metric_period_values': ('metric_id=? AND reference_period=?', (mid, period)),
        }
        for table, (where, args) in related.items():
            if table in tables:
                record[table] = rows(db, f'SELECT * FROM {table} WHERE {where}', args)
        db.execute('INSERT INTO repeat_fetch_repair_audit VALUES (?,?,?)',
                   (repaired_at, row['id'], json.dumps(record)))
        if 'release_dispatch_state' in tables:
            db.execute("""UPDATE release_dispatch_state SET status='retry',release_id=NULL,processed_at=NULL,
              last_error='Repeat fetch removed; awaiting the scheduled reference period' WHERE release_id=?""", (row['id'],))
        for table in ['source_release_records', 'metric_release_vintages']:
            if table in tables:
                where, args = related[table]
                db.execute(f'DELETE FROM {table} WHERE {where}', args)
        db.execute('DELETE FROM releases WHERE id=?', (row['id'],))
        affected.setdefault((mid, period), set()).add(timestamp)
    for (mid, period), removed_times in affected.items():
        publications = rows(db, 'SELECT * FROM releases WHERE metric_id=? AND period_date=? ORDER BY julianday(released_at),id', (mid, period))
        latest = publications[-1]
        # Refreshes may have overwritten the observation timestamp even before
        # the false release. Restore the timestamp of its retained publication.
        if 'observations' in tables:
            # Keep the observation vintage key: a historical row may already
            # own the retained publication's date. Only publication time changes.
            for removed_time in removed_times:
                db.execute('UPDATE observations SET released_at=? WHERE metric_id=? AND date=? AND value=? AND is_latest=1 AND released_at=?',
                           (latest['released_at'], mid, period, latest['value'], removed_time))
        if 'metric_period_values' in tables:
            # Observation snapshots also carry genuine revisions. Never rebuild
            # their values from the (potentially incomplete) releases table.
            replacement = first_retained_revision(db, tables, mid, period, publications[0])
            for removed_time in removed_times:
                db.execute('''UPDATE metric_period_values SET revised_released_at=?,revised_vintage_date=?
                  WHERE metric_id=? AND reference_period=? AND revised_released_at=? AND final_revision_value=?''',
                           (latest['released_at'], latest['released_at'][:10], mid, period, removed_time, latest['value']))
                db.execute('''UPDATE metric_period_values SET revision_1_value=?,revision_1_at=?
                  WHERE metric_id=? AND reference_period=? AND revision_1_at=?''',
                           (replacement['value'] if replacement else None,
                            replacement['released_at'] if replacement else None, mid, period, removed_time))
    if 'release_poll_state' in tables and 'release_dispatch_state' in tables:
        db.execute("""UPDATE release_poll_state SET status='retry' WHERE EXISTS (
          SELECT 1 FROM release_dispatch_state d WHERE d.metric_id=release_poll_state.metric_id
          AND d.scheduled_at=release_poll_state.scheduled_at AND d.status='retry')""")
    return len(invalid_ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='data/macro-with-release-history.db')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    path = Path(args.database).resolve(strict=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    candidates = find_repeated_fetches(db)
    print(json.dumps({'repeatFetches': len(candidates), 'metrics': sorted({r['metric_id'] for r in candidates}), 'applied': args.apply}, indent=2))
    if args.apply and candidates:
        backup = path.with_name(path.stem + '.before-repeat-fetch-repair-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.db')
        with sqlite3.connect(backup) as copy:
            db.backup(copy)
        print('Backup:', backup)
        with db:
            repair(db, candidates)
        assert not find_repeated_fetches(db), 'Repair must be idempotent'
        assert db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
    db.close()


if __name__ == '__main__':
    main()
