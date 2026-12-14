"""Quarantine the legacy UK confidence balance ledger after remapping to OECD's index.

Balances and amplitude-adjusted indexes are different units. Preserve the old
ledger for review; retain the freshly downloaded OECD observation history.
"""
import argparse
import datetime
import json
import sqlite3


def repair(connection):
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA busy_timeout=30000')
    connection.execute('BEGIN IMMEDIATE')
    connection.execute('CREATE TABLE IF NOT EXISTS source_remap_audit (migration TEXT PRIMARY KEY,applied_at TEXT,records TEXT)')
    key = 'uk-business-confidence-oecd-amplitude-index-v1'
    if connection.execute('SELECT 1 FROM source_remap_audit WHERE migration=?', (key,)).fetchone():
        return False
    # Do not remove a ledger until the verified replacement history is present.
    current = connection.execute("SELECT count(*) FROM observations WHERE metric_id='uk-business-confidence' AND is_latest=1 AND value>50").fetchone()[0]
    if current < 12:
        raise ValueError('Backfill the verified OECD index before migrating its ledger')
    saved = {}
    for table in ['releases', 'source_release_records', 'metric_release_vintages', 'metric_period_values']:
        saved[table] = [dict(row) for row in connection.execute(f"SELECT * FROM {table} WHERE metric_id='uk-business-confidence'")]
    connection.execute('INSERT INTO source_remap_audit VALUES (?,?,?)', (key, datetime.datetime.now(datetime.timezone.utc).isoformat(), json.dumps(saved)))
    for table in ['releases', 'source_release_records', 'metric_release_vintages']:
        connection.execute(f"DELETE FROM {table} WHERE metric_id='uk-business-confidence'")
    connection.execute("""UPDATE metric_period_values SET consensus_value=NULL,consensus_source=NULL,consensus_captured_at=NULL,
      first_release_value=NULL,first_release_at=NULL,revision_1_value=NULL,revision_1_at=NULL
      WHERE metric_id='uk-business-confidence'""")
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='data/macro-with-release-history.db')
    args = parser.parse_args()
    with sqlite3.connect(args.database) as connection:
        print(json.dumps({'database': args.database, 'changed': repair(connection)}))
