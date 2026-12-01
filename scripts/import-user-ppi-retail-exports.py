"""Backfill dated PPI releases and undated PPI/retail rate snapshots."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796021360509.json': ('US PPI MoM_1M', 'us-ppi-final-demand-mom', True),
    'response_1796021390127.json': ('US PPI Excluding Food Energy Trade MoM SA_1M', 'us-ppi-core-mom', False),
    'response_1796021420963.json': ('US Retail Excluding Motor Vehicle Dealers and Gasoline Station SA_1M', 'us-retail-total-ex-auto-gas', False),
}


def main():
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    captures = []
    for filename, (code, metric_id, dated) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        assert data['count'] == len(data['results']) and data['total_pages'] == 1 and data['results']
        seen = set()
        for row in data['results']:
            assert row['qhcode'] == code
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            assert bool(row['releasedate']) == dated
            if not dated:
                assert row['estimates'] is None
            else:
                assert datetime.fromisoformat(row['releasedate']) > datetime.fromisoformat(row['date'])
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            assert period not in seen
            seen.add(period)
        captures.append((filename,raw,hashlib.sha256(raw).hexdigest(),metric_id,dated,data['results']))

    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-ppi-retail-import-{stamp}.bak')
    with sqlite3.connect(backup) as target:
        db.backup(target)
    archive = ROOT / 'data/user-rate-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts': [],
        'policy': 'Dated release actuals/estimates fill missing first release/consensus. Undated rate snapshots fill only missing revised_value. Existing nonnull values preserved.',
        'timestamp_note': 'Source release timestamps have no timezone; preserved exactly.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_rate_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,released_at TEXT,actual REAL NOT NULL,consensus REAL,
          raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename, raw, digest, metric_id, dated, rows in captures:
            (archive / filename).write_bytes(raw)
            metric = db.execute('SELECT region,unit,frequency,transform FROM metrics WHERE id=?',(metric_id,)).fetchone()
            assert metric and metric['region']=='US' and metric['unit']=='percent' and metric['frequency']=='monthly'
            assert metric['transform']=='pct_change_mom'
            stats = {'file': filename, 'metric_id': metric_id, 'source_rows': len(rows),
                     'archived_rows_added': 0, 'periods_added': 0, 'consensus_filled': 0,
                     'first_release_filled': 0, 'latest_rate_filled': 0,
                     'existing_latest_preserved': 0, 'release_records_added': 0,
                     'conflicts': 0, 'from': min(r['date'][:7] for r in rows),
                     'through': max(r['date'][:7] for r in rows)}
            for i, row in enumerate(rows):
                period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_rate_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest,i,filename,row['qhcode'],metric_id,period,row['date'],row['releasedate'],
                            row['actual'],row['estimates'],json.dumps(row),now))
                stats['archived_rows_added'] += db.total_changes-before
                current = db.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (metric_id,period)).fetchone()
                if current is None:
                    db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(metric_id,period))
                    stats['periods_added'] += 1
                    current = db.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                         (metric_id,period)).fetchone()
                if dated:
                    for column, value in (('consensus_value',row['estimates']),('first_release_value',row['actual'])):
                        if value is None:
                            continue
                        if current[column] is None:
                            if column == 'consensus_value':
                                db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                                  WHERE metric_id=? AND reference_period=?''',
                                  (value,'user-qhcode-export',now,metric_id,period))
                                stats['consensus_filled'] += 1
                            else:
                                db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                                  WHERE metric_id=? AND reference_period=?''',
                                  (value,row['releasedate'],metric_id,period))
                                stats['first_release_filled'] += 1
                        elif abs(current[column]-value)>1e-9:
                            report['conflicts'].append({'metric_id':metric_id,'period':period,'column':column,
                                                        'existing':current[column],'supplied':value})
                            stats['conflicts'] += 1
                    note = (f'User QHCode export; file={filename}; sha256={digest}; source_date={row["date"]}; '
                            f'qhcode={row["qhcode"]}; timezone unspecified; actual interpreted as release actual.')
                    before = db.total_changes
                    db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                      SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                      AND reference_period=? AND substr(released_at,1,19)=? AND value=? AND expected_value IS ?)''',
                      (metric_id,period,row['releasedate'],row['actual'],row['estimates'],note,
                       metric_id,period,row['releasedate'],row['actual'],row['estimates']))
                    stats['release_records_added'] += db.total_changes-before
                elif current['revised_value'] is None:
                    db.execute('UPDATE metric_period_values SET revised_value=? WHERE metric_id=? AND reference_period=?',
                               (row['actual'],metric_id,period))
                    stats['latest_rate_filled'] += 1
                else:
                    stats['existing_latest_preserved'] += 1
            if stats['latest_rate_filled']:
                db.execute('''UPDATE metrics SET earliest_available=(SELECT MIN(reference_period) FROM metric_period_values WHERE metric_id=?),
                  observation_count=(SELECT COUNT(*) FROM metric_period_values WHERE metric_id=? AND revised_value IS NOT NULL),
                  last_ingested_at=? WHERE id=?''',(metric_id,metric_id,now,metric_id))
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_ppi_retail_last_import',now))
    for _, _, digest, metric_id, dated, rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_rate_export_records WHERE source_sha256=?',(digest,)).fetchone()[0] == len(rows)
        for row in rows:
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            saved = db.execute('SELECT consensus_value,first_release_value,revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                               (metric_id,period)).fetchone()
            assert saved is not None
            if dated:
                assert saved['first_release_value'] is not None and saved['consensus_value'] is not None
            else:
                assert saved['revised_value'] is not None
    report['verified'] = {mid: dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release,SUM(revised_value IS NOT NULL) latest_rate
      FROM metric_period_values WHERE metric_id=?''',(mid,)).fetchone())
                          for mid in (x[1] for x in FILES.values())}
    db.close()
    output = ROOT / 'data/reports' / f'user-ppi-retail-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**{k:v for k,v in report.items() if k!='conflicts'}},indent=2))


if __name__ == '__main__':
    main()
