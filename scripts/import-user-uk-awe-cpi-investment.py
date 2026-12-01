"""Archive three UK QHCode exports and repair verified earnings/investment mappings."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796023416723.json': ('UK Average Weekly Earning 3M YoY_1M', 'uk-awe-total-yoy', 'monthly', 'dated'),
    'response_1796023575315.json': ('UK CPI Core MoM SA_1M', None, 'monthly', 'undated'),
    'response_1796023624816.json': ('UK Business Investment YoY SA_1Q', 'uk-business-investment-yoy', 'quarterly', 'undated'),
}


def period_of(row, frequency):
    date = datetime.fromisoformat(row['date'])
    if frequency == 'monthly':
        return date.strftime('%Y-%m-01')
    assert date.month in (3, 6, 9, 12)
    return f'{date.year:04d}-{date.month - 2:02d}-01'


def main():
    captures = []
    for filename, (code, mid, frequency, mode) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        rows = data['results']
        assert data['total_pages'] == 1 and data['count'] == len(rows) and rows
        seen = set()
        for row in rows:
            assert row['qhcode'] == code and isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            if mode == 'undated':
                assert row['releasedate'] is None and row['estimates'] is None
            elif row['releasedate']:
                datetime.fromisoformat(row['releasedate'])
            period = period_of(row, frequency)
            assert period not in seen
            seen.add(period)
        captures.append((filename,raw,hashlib.sha256(raw).hexdigest(),mid,frequency,mode,rows))

    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-uk-user-import-{stamp}.bak')
    with sqlite3.connect(backup) as target:
        db.backup(target)
    archive = ROOT / 'data/user-uk-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts_preserved': [],
        'policy': 'Every raw row archived. Correct AWE Total Pay fields only where existing values match the wrong ex-bonus release. Undated CPI/core and investment snapshots do not supply consensus or first-release vintages. One investment quarter is updated using corroborating ONS provisional and revised bulletins.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_uk_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT,reference_period TEXT NOT NULL,source_date TEXT NOT NULL,
          released_at TEXT,actual REAL NOT NULL,consensus REAL,mapping_status TEXT NOT NULL,
          mapping_note TEXT NOT NULL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename,raw,digest,mid,frequency,mode,rows in captures:
            (archive / filename).write_bytes(raw)
            mapping_status = 'mapped' if mid else 'pending_mapping'
            mapping_note = ('Source says seasonally adjusted core CPI MoM, while the ONS core CPI monthly rate is not seasonally adjusted; ONS does not yet publish a matching SA CPI series.'
                            if mid is None else 'Exact Total Pay 3M YoY mapping; archive conflicts from previously mixed ex-bonus events.'
                            if mid == 'uk-awe-total-yoy' else 'Exact business investment YoY measure; snapshot is undated and cannot establish a release vintage.')
            stats = {'file':filename,'metric_id':mid,'source_rows':len(rows),'archived_rows_added':0,
                     'first_release_corrected':0,'consensus_corrected':0,'consensus_filled':0,
                     'source_release_records_added':0,'existing_periods':0,'mapping_status':mapping_status,
                     'from':min(period_of(r,frequency) for r in rows),'through':max(period_of(r,frequency) for r in rows)}
            for i,row in enumerate(rows):
                period = period_of(row,frequency)
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_uk_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest,i,filename,row['qhcode'],mid,period,row['date'],row['releasedate'],
                            row['actual'],row['estimates'],mapping_status,mapping_note,json.dumps(row),now))
                stats['archived_rows_added'] += db.total_changes-before
                if mid is None:
                    continue
                current = db.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (mid,period)).fetchone()
                assert current is not None
                stats['existing_periods'] += 1
                if mid != 'uk-awe-total-yoy' or row['releasedate'] is None:
                    continue
                if current['first_release_value'] is not None and abs(current['first_release_value']-row['actual'])>1e-9:
                    wrong = db.execute('''SELECT 1 FROM source_release_records WHERE metric_id=? AND reference_period=?
                      AND notes LIKE '%ex Bonus%' AND abs(value-?)<0.000001 LIMIT 1''',
                      (mid,period,current['first_release_value'])).fetchone()
                    if wrong:
                        db.execute('''UPDATE metric_period_values SET first_release_value=?
                          WHERE metric_id=? AND reference_period=?''',(row['actual'],mid,period))
                        stats['first_release_corrected'] += 1
                    else:
                        report['conflicts_preserved'].append({'metric_id':mid,'period':period,'column':'first_release_value',
                                                              'existing':current['first_release_value'],'supplied':row['actual']})
                if row['estimates'] is not None:
                    if current['consensus_value'] is None:
                        db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                          WHERE metric_id=? AND reference_period=?''',
                          (row['estimates'],'user-qhcode-export',now,mid,period))
                        stats['consensus_filled'] += 1
                    elif abs(current['consensus_value']-row['estimates'])>1e-9:
                        wrong = db.execute('''SELECT 1 FROM source_release_records WHERE metric_id=? AND reference_period=?
                          AND notes LIKE '%ex Bonus%' AND expected_value IS NOT NULL
                          AND abs(expected_value-?)<0.000001 LIMIT 1''',
                          (mid,period,current['consensus_value'])).fetchone()
                        if wrong:
                            db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                              WHERE metric_id=? AND reference_period=?''',
                              (row['estimates'],'user-qhcode-export',now,mid,period))
                            stats['consensus_corrected'] += 1
                        else:
                            report['conflicts_preserved'].append({'metric_id':mid,'period':period,'column':'consensus_value',
                                                                  'existing':current['consensus_value'],'supplied':row['estimates']})
                note=(f'User QHCode UK Total Pay 3M YoY export; file={filename}; sha256={digest}; '
                      f'source_date={row["date"]}; timezone unspecified.')
                before = db.total_changes
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                  AND reference_period=? AND substr(released_at,1,10)=? AND value=? AND expected_value IS ?)''',
                  (mid,period,row['releasedate'],row['actual'],row['estimates'],note,
                   mid,period,row['releasedate'][:10],row['actual'],row['estimates']))
                stats['source_release_records_added'] += db.total_changes-before
            report['files'].append(stats)

        # ONS provisional Q2 2026 release reported 0.8%; the revised release and
        # the November Q3 table report 5.2%. Preserve the original first vintage.
        quarter = '2026-04-01'
        old = db.execute('SELECT first_release_value,revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                         ('uk-business-investment-yoy',quarter)).fetchone()
        assert old and abs(old['revised_value']-0.8)<1e-9
        supplied = next(r['actual'] for filename,_,_,mid,_,_,rows in captures if mid=='uk-business-investment-yoy'
                        for r in rows if period_of(r,'quarterly')==quarter)
        assert abs(supplied-5.2)<1e-9
        db.execute('''UPDATE metric_period_values SET first_release_value=COALESCE(first_release_value,0.8),
          first_release_at=CASE WHEN first_release_value IS NULL THEN '2026-08-13' ELSE first_release_at END,
          revised_value=5.2,revised_released_at='2026-09-30',revised_vintage_date='2026-09-30',
          source_raw_value=5.2,source_observation_id=NULL WHERE metric_id=? AND reference_period=?''',
          ('uk-business-investment-yoy',quarter))
        db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,supporting_doc_url,notes)
          SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
          AND reference_period=? AND released_at=? AND value=?)''',
          ('uk-business-investment-yoy',quarter,'2026-08-13',0.8,
           'https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/businessinvestment/apriltojune2026provisionalresults',
           'ONS Q2 2026 provisional result: 0.8% above same quarter in 2025.',
           'uk-business-investment-yoy',quarter,'2026-08-13',0.8))
        report['official_investment_correction']={'metric_id':'uk-business-investment-yoy','reference_period':quarter,
            'first_release_value':0.8,'first_release_at':'2026-08-13','prior_latest_value':old['revised_value'],
            'revised_value':5.2,'revised_released_at':'2026-09-30',
            'provisional_url':'https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/businessinvestment/apriltojune2026provisionalresults',
            'revised_url':'https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/businessinvestment/apriltojune2026revisedresults'}
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_uk_exports_last_import',now))
    for _,_,digest,_,_,_,rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_uk_export_records WHERE source_sha256=?',(digest,)).fetchone()[0]==len(rows)
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    report['verified']={mid:dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release,SUM(revised_value IS NOT NULL) latest
      FROM metric_period_values WHERE metric_id=?''',(mid,)).fetchone())
      for mid in ('uk-awe-total-yoy','uk-core-cpi-mom','uk-business-investment-yoy')}
    db.close()
    output=ROOT/'data/reports'/f'user-uk-awe-cpi-investment-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**{k:v for k,v in report.items() if k!='conflicts_preserved'}},indent=2))


if __name__=='__main__':
    main()
