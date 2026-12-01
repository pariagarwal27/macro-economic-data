"""Import an undated industrial production YoY snapshot as latest saved rates."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILENAME = 'response_1796022693425.json'
QHCODE = 'US Industrial Production YoY SA_1M'
METRIC_ID = 'us-industrial-production'

raw = (Path.home() / 'Downloads' / FILENAME).read_bytes()
digest = hashlib.sha256(raw).hexdigest()
data = json.loads(raw.decode('utf-8-sig'))
rows = data['results']
assert data['total_pages'] == 1 and data['count'] == len(rows) and rows
periods = set()
for row in rows:
    assert row['qhcode'] == QHCODE and row['releasedate'] is None and row['estimates'] is None
    assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
    period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
    assert period not in periods
    periods.add(period)

now = datetime.now(timezone.utc).isoformat()
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row
metric = db.execute('SELECT region,unit,frequency,transform FROM metrics WHERE id=?',(METRIC_ID,)).fetchone()
assert metric and tuple(metric) == ('US','percent','monthly','pct_change_yoy')
backup = DB.with_name(f'{DB.name}.before-industrial-yoy-import-{stamp}.bak')
with sqlite3.connect(backup) as target:
    db.backup(target)
archive = ROOT / 'data/user-rate-exports' / stamp
archive.mkdir(parents=True)
(archive / FILENAME).write_bytes(raw)
stats = {'file':FILENAME,'metric_id':METRIC_ID,'source_rows':len(rows),'archived_rows_added':0,
         'periods_added':0,'latest_rates_filled':0,'existing_latest_preserved':0,
         'from':min(periods),'through':max(periods)}
with db:
    db.execute('''CREATE TABLE IF NOT EXISTS user_rate_export_records (
      source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
      qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
      source_date TEXT NOT NULL,released_at TEXT,actual REAL NOT NULL,consensus REAL,
      raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
      PRIMARY KEY(source_sha256,row_number))''')
    for i,row in enumerate(rows):
        period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
        before = db.total_changes
        db.execute('INSERT OR IGNORE INTO user_rate_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                   (digest,i,FILENAME,QHCODE,METRIC_ID,period,row['date'],None,row['actual'],None,json.dumps(row),now))
        stats['archived_rows_added'] += db.total_changes-before
        current = db.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                             (METRIC_ID,period)).fetchone()
        if current is None:
            db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(METRIC_ID,period))
            stats['periods_added'] += 1
        if current is None or current['revised_value'] is None:
            db.execute('UPDATE metric_period_values SET revised_value=? WHERE metric_id=? AND reference_period=?',
                       (row['actual'],METRIC_ID,period))
            stats['latest_rates_filled'] += 1
        else:
            stats['existing_latest_preserved'] += 1
    db.execute('''UPDATE metrics SET earliest_available=(SELECT MIN(reference_period) FROM metric_period_values WHERE metric_id=?),
      observation_count=(SELECT COUNT(*) FROM metric_period_values WHERE metric_id=? AND revised_value IS NOT NULL),
      last_ingested_at=? WHERE id=?''',(METRIC_ID,METRIC_ID,now,METRIC_ID))
    db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_industrial_yoy_last_import',now))
assert db.execute('SELECT COUNT(*) FROM user_rate_export_records WHERE source_sha256=?',(digest,)).fetchone()[0] == len(rows)
for period in periods:
    assert db.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                      (METRIC_ID,period)).fetchone()[0] is not None
verified = dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
  SUM(first_release_value IS NOT NULL) first_release,SUM(revised_value IS NOT NULL) latest_rates
  FROM metric_period_values WHERE metric_id=?''',(METRIC_ID,)).fetchone())
db.close()
report={'database':str(DB),'backup':str(backup),'stats':stats,'verified':verified,
        'policy':'Undated actuals fill only missing latest saved rate values. Existing values are preserved. No consensus, first release, or release time inferred.'}
output = ROOT / 'data/reports' / f'user-industrial-yoy-import-{stamp}.json'
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({'report':str(output),**report},indent=2))
