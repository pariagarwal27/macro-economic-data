"""Reconcile UK unemployment observations from ONS MGSX CSV and X01 workbook.

Usage: python scripts/backfill-uk-unemployment.py MGSX.csv X01.xlsx
Dates on MGSX are middle months; store the end month of the rolling period.
The X01 figures are single-month estimates and are stored under a separate ID.
"""
import csv
import datetime as dt
import sqlite3
import sys
from pathlib import Path
import openpyxl

root = Path(__file__).resolve().parent.parent
csv_path, workbook_path = map(Path, sys.argv[1:3])
headline = {}
with csv_path.open(encoding='utf-8-sig', newline='') as file:
    for row in csv.reader(file):
        if len(row) < 2:
            continue
        try:
            middle = dt.datetime.strptime(row[0].strip(), '%Y %b')
            value = float(row[1])
        except ValueError:
            continue
        end = (middle.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        headline[end.strftime('%Y-%m-%d')] = value

sheet = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)['X01 SM Estimates']
single = {}
for row in sheet.iter_rows(min_row=8, values_only=True):
    date, rate = row[24], row[27]  # Y and AB: UK age 16+ single-month rate
    if isinstance(date, dt.datetime) and isinstance(rate, (float, int)):
        single[date.strftime('%Y-%m-%d')] = float(rate)
if len(headline) < 300 or len(single) < 300 or headline.get('2026-09-01') != 4.6:
    raise ValueError('Source data did not match expected ONS series; no changes made')

db = sqlite3.connect(root / 'data' / 'macro.db', timeout=30)
backup_path = root / 'data' / 'macro_before_uk_unemployment_repair.db'
with sqlite3.connect(backup_path) as backup:
    db.backup(backup)
stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
vintage = 'ons-2026-11-17'
with db:
    db.execute("""INSERT INTO metrics (id,region,category,subcategory,name,short_name,description,source,series_id,transform,frequency,unit,importance,official_url,docs_url,release_name)
      VALUES ('uk-unemployment-single-month','UK','jobs','unemployment','UK Unemployment Rate Single Month','UK U-Rate Single Month',
      'ONS X01 seasonally adjusted unemployment rate, age 16 and over, single-month estimate.','ons','X01_16PLUS_SINGLE','level','monthly','percent','supporting',
      'https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/datasets/labourforcesurveysinglemonthestimatesx01',
      'https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/datasets/labourforcesurveysinglemonthestimatesx01','Labour Market') ON CONFLICT(id) DO NOTHING""")
    for metric, points in [('uk-unemployment', headline), ('uk-unemployment-single-month', single)]:
        db.execute('UPDATE observations SET is_latest=0 WHERE metric_id=?', (metric,))
        for date, value in points.items():
            db.execute('DELETE FROM observations WHERE metric_id=? AND date=? AND vintage_date=?', (metric, date, vintage))
            db.execute('INSERT INTO observations(metric_id,date,value,raw_value,released_at,vintage_date,is_latest) VALUES(?,?,?,?,?,?,1)',
                       (metric, date, value, value, None, vintage))
        db.execute('UPDATE metrics SET earliest_available=?, observation_count=?, last_ingested_at=? WHERE id=?', (min(points), len(points), stamp, metric))
    # Correct the November release's mislabelled period and previous reading.
    db.execute("""UPDATE releases SET period_date='2026-09-01', prior_period_date='2026-08-01',
        prior_period_value=?, change_vs_prior_period=value-?, prior_release_value=NULL,
        change_vs_prior_release=NULL WHERE metric_id='uk-unemployment' AND id=6251""", (headline['2026-08-01'], headline['2026-08-01']))
print(f'Backfilled {len(headline)} official three-month rates and {len(single)} single-month rates; backup: {backup_path}')
