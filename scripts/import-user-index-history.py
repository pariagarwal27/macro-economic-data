"""Backfill supplied index snapshots without inventing release vintages."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    'response_1796020689644.json': ('US CPI Core Index SA_1M', 'us-cpi-core'),
    'response_1796020571984.json': ('US University of Michigan Consumer Sentiment Index Final NSA_1M', 'us-umich-sentiment'),
    'response_1796020709025.json': ('US CPI Apparel SA_1M', 'us-cpi-apparel'),
    'response_1796020727184.json': ('US CPI Energy SA_1M', 'us-cpi-energy'),
    'response_1796020888697.json': ('US CPI Recreation SA_1M', 'us-cpi-recreation'),
    'response_1796020918439.json': ('US CPI Food and beverages SA_1M', 'us-cpi-food-beverages'),
    'response_1796022784177.json': ('US CPI Apparel SA_1M', 'us-cpi-apparel'),
    'response_1796022801604.json': ('US CPI Education and Communication SA_1M', 'us-cpi-education-communication'),
    'response_1796022881053.json': ('US CPI Energy SA_1M', 'us-cpi-energy'),
    'response_1796022969980.json': ('US CPI Food and beverages SA_1M', 'us-cpi-food-beverages'),
}

NEW_METRICS = {
    'us-cpi-recreation': ('CPI — Recreation', 'Recreation', 'BLS CPI recreation major group, seasonally adjusted.', 'CUSR0000SAR'),
    'us-cpi-food-beverages': ('CPI — Food and Beverages', 'Food and Beverages', 'BLS CPI food and beverages major group, seasonally adjusted.', 'CUSR0000SAF'),
    'us-cpi-education-communication': ('CPI — Education and Communication', 'Education and Communication', 'BLS CPI education and communication major group, seasonally adjusted.', 'CUSR0000SAE'),
}

def main():
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    captures = []
    for name, (code, mid) in FILES.items():
        raw = (Path.home() / 'Downloads' / name).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        assert data['total_pages'] == 1 and data['count'] == len(data['results'])
        seen = set()
        for row in data['results']:
            assert row['qhcode'] == code and row['releasedate'] is None and row['estimates'] is None
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            assert period not in seen
            seen.add(period)
        captures.append((name, mid, raw, data['results']))
    db = ROOT / 'data/dashboard-release-history.db'
    backup = db.with_name(db.name + f'.before-index-import-{stamp}.bak')
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    with sqlite3.connect(backup) as b:
        c.backup(b)
    archive = ROOT / 'data/user-index-exports' / stamp
    archive.mkdir(parents=True)
    report = {'database': str(db), 'backup': str(backup), 'files': [], 'conflicts': [],
              'policy': 'Raw actuals archived. Missing latest saved values (revised_value) filled; existing non-null values preserved. No first release, consensus or release timestamps inferred.'}
    with c:
        for mid, (name, short_name, description, series_id) in NEW_METRICS.items():
            c.execute('''INSERT OR IGNORE INTO metrics
              (id,region,category,subcategory,name,short_name,description,source,series_id,
               transform,frequency,unit,importance,official_url,docs_url,release_name)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
              (mid,'US','inflation','us_cpi_component',name,short_name,description,'bls',series_id,
               'level','monthly','index','medium','https://www.bls.gov/cpi',
               'https://www.bls.gov/cpi/additional-resources/cpi-item-aggregation.htm','Consumer Price Index'))
            assert c.execute('SELECT series_id FROM metrics WHERE id=?',(mid,)).fetchone()[0] == series_id
        c.execute('''CREATE TABLE IF NOT EXISTS user_index_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,actual REAL NOT NULL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for name, mid, raw, rows in captures:
            (archive / name).write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            metric = c.execute('SELECT unit,transform,frequency FROM metrics WHERE id=?', (mid,)).fetchone()
            assert metric and tuple(metric) == ('index', 'level', 'monthly')
            stats = {'file': name, 'metric_id': mid, 'source_rows': len(rows), 'archived_added': 0,
                     'periods_added': 0, 'latest_values_filled': 0, 'existing_equal': 0, 'existing_different_preserved': 0}
            for i, row in enumerate(rows):
                period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                before = c.total_changes
                c.execute('INSERT OR IGNORE INTO user_index_export_records VALUES (?,?,?,?,?,?,?,?,?,?)',
                          (digest,i,name,row['qhcode'],mid,period,row['date'],row['actual'],json.dumps(row),now))
                stats['archived_added'] += c.total_changes-before
                current = c.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?', (mid,period)).fetchone()
                if current is None:
                    c.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)', (mid,period))
                    stats['periods_added'] += 1
                if current is None or current['revised_value'] is None:
                    c.execute('UPDATE metric_period_values SET revised_value=?,source_raw_value=? WHERE metric_id=? AND reference_period=?',
                              (row['actual'],row['actual'],mid,period))
                    stats['latest_values_filled'] += 1
                elif abs(current['revised_value']-row['actual']) <= 1e-9:
                    stats['existing_equal'] += 1
                else:
                    stats['existing_different_preserved'] += 1
                    report['conflicts'].append({'metric_id':mid,'period':period,'existing':current['revised_value'],'supplied':row['actual']})
            stats['from'] = min(r['date'][:7] for r in rows)
            stats['through'] = max(r['date'][:7] for r in rows)
            report['files'].append(stats)
            if mid in NEW_METRICS:
                c.execute('''UPDATE metrics SET earliest_available=(SELECT MIN(reference_period)
                  FROM metric_period_values WHERE metric_id=?), observation_count=(SELECT COUNT(*)
                  FROM metric_period_values WHERE metric_id=? AND revised_value IS NOT NULL),
                  last_ingested_at=? WHERE id=?''',(mid,mid,now,mid))
        c.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)', ('user_index_history_last_import',now))
    report['verified'] = {}
    for name, mid, raw, rows in captures:
        digest = hashlib.sha256(raw).hexdigest()
        assert c.execute('SELECT COUNT(*) FROM user_index_export_records WHERE source_sha256=?',(digest,)).fetchone()[0] == len(rows)
        for row in rows:
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            assert c.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',(mid,period)).fetchone()[0] is not None
        report['verified'][mid] = dict(c.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
          SUM(first_release_value IS NOT NULL) first_release,SUM(revised_value IS NOT NULL) latest_values FROM metric_period_values WHERE metric_id=?''',(mid,)).fetchone())
    c.close()
    path = ROOT / 'data/reports' / f'user-index-import-{stamp}.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(path),**{k:v for k,v in report.items() if k!='conflicts'}},indent=2))

if __name__ == '__main__':
    main()
