"""Apply official schedule evidence independently of failing fetchers.

Dry run: python Economic_calendar/refresh_verified_schedules.py
Apply:   python Economic_calendar/refresh_verified_schedules.py --apply --database PATH

Evidence was verified on 2026-12-10. These one-time announcements expire;
they are never extrapolated into subsequent releases. Estimated clock times
are stored as approximate deadlines, never as exact fetch instants. The
existing calendar is backed up before the transaction and unrelated records
are preserved.
"""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from db.load_calendar_to_db import ensure_table, archive_calendar


def verified_records(now=None):
    now = now or datetime.now(timezone.utc)
    # "Not announced" is a point-in-time check and is not valid indefinitely.
    unannounced_checked_on = '2026-12-10'
    groups = [
        (['uk-citi-yougov-inflation-exp-1y', 'uk-citi-yougov-inflation-exp-5-10y'],
         'YouGov/Citi', 'CITI_YOUGOV', None, None, 'not_announced',
         'https://yougov.com/en-gb/content/economy',
         'Official YouGov and Citi publisher discovery pages were reachable on 2026-12-10, but no public future Citi/YouGov inflation tracker date was posted. A subscriber-only notice may exist; the next public release date remains unconfirmed.'),
        (['us-ahe-mom', 'us-participation', 'us-payrolls-level', 'us-nfp', 'us-unemployment', 'us-ahe'],
         'BLS', 'Employment Situation', '2027-01-08', '2027-01-08T08:30:00-05:00', 'success',
         'https://www.bls.gov/schedule/2027/home.htm',
         'BLS annual 2027 schedule: Employment Situation, December 2026 reference period, January 8 2027 at 08:30 Eastern.'),
        (['us-jolts-openings'], 'BLS', 'JOLTS', '2027-01-05', '2027-01-05T10:00:00-05:00', 'success',
         'https://www.bls.gov/schedule/2027/home.htm',
         'BLS annual 2027 schedule: Job Openings and Labor Turnover Survey, November 2026 reference period, January 5 2027 at 10:00 Eastern.'),
        (['us-ism-services-pmi'], 'ISM', 'ISM', '2027-01-07', '2027-01-07T10:00:00-05:00', 'success',
         'https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/november/',
         'ISM November 2026 Services PMI report announces December-data publication on January 7 2027 at 10:00 a.m. ET.'),
        (['uk-dmp-inflation-exp-1y', 'uk-dmp-inflation-exp-3y', 'uk-dmp-own-price-exp-1y', 'uk-dmp-wage-exp-1y'],
         'BoE', 'DMP', '2027-01-08', None, 'tentative', 'https://decisionmakerpanel.co.uk/data/',
         'The official DMP survey project data page explicitly announces next data release January 8 2027 as Tentative; publication time unconfirmed.'),
        (['ea-wage-tracker', 'ea-wage-tracker-ex-oneoff'], 'ECB', 'WAGE_TRACKER', '2026-12-18', None, 'success',
         'https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.pr261104~caf181d7ac.en.html',
         'The ECB November 4 2026 Wage Tracker press release explicitly announces exceptional publication on December 18 2026 following the December Governing Council meeting; clock time unconfirmed.'),
        (['us-nyfed-sce-1y', 'us-nyfed-sce-3y', 'us-nyfed-sce-5y', 'us-nyfed-sce-labor-earnings-1y',
          'us-nyfed-sce-finance-income-1y', 'us-nyfed-sce-labor-job-finding-1y', 'us-nyfed-sce-labor-job-separation-1y',
          'us-nyfed-sce-finance-spending-1y', 'us-nyfed-sce-labor-unemployment-1y'],
         'NY Fed', 'SCE', '2027-01-08', '2027-01-08T11:00:00-05:00', 'success',
         'https://www.newyorkfed.org/medialibrary/research/interactives/data/cmdCalendar/cmdCalendar.csv',
         'Official CMD calendar CSV explicitly lists 1/8/2027 11:00 for Survey of Consumer Expectations: Press release and data update, /microeconomics/sce. Calendar page states Eastern Time.'),
    ]
    rows = []
    for ids, source, family, day, stamp, status, url, evidence in groups:
        if status == 'not_announced' and now.date().isoformat() != unannounced_checked_on:
            continue
        if stamp:
            if datetime.fromisoformat(stamp) <= now:
                continue
        elif day and day < now.date().isoformat():
            continue
        rows.extend(dict(metric_id=metric, metric=metric, source=source, family=family,
                         next_release_date=day, next_release_at=stamp, status=status,
                         official_source=url, official_evidence=evidence + ' Verified 2026-12-10.',
                         release_time_kind='exact' if stamp else 'unknown', updated_at=now.isoformat())
                    for metric in ids)
    approximate_groups = [
        (['uk-inflation-exp-1y', 'uk-inflation-exp-2y', 'uk-inflation-exp-5y'],
         'BoE', 'IAS', '2026-12-11', '2026-12-11T09:30:00+00:00',
         'https://www.bankofengland.co.uk/news/upcoming',
         'Official BoE upcoming listing announces the November 2026 Inflation Attitudes Survey for December 11 but gives no time. Approx. 09:30 GMT is based on the Bank historical IAS publication notice. This is an estimate, not a current exact-time announcement. Historical time source: https://www.bankofengland.co.uk/-/media/boe/files/news/2006/december/boe-gfk-nop-inflation-attitudes-survey-pre-notification-of-publication-dates.pdf'),
        (['us-cleveland-median-cpi', 'us-cleveland-median-cpi-mom',
          'us-cleveland-trimmed-cpi', 'us-cleveland-trimmed-cpi-mom'],
         'Cleveland Fed', 'CLEVELAND_CPI', '2026-12-10', '2026-12-10T08:30:00-05:00',
         'https://www.clevelandfed.org/indicators-and-data/median-cpi',
         'Cleveland Fed says its median and trimmed-mean measures use the monthly BLS CPI report but does not announce its own posting time. Approx. earliest availability is the BLS CPI release at 08:30 ET; the Cleveland calculation may appear later. BLS schedule: https://www.bls.gov/schedule/news_release/cpi.htm'),
        (['ea-employment-yoy', 'ea-employment-qoq', 'ea-employment-rate',
          'ea-inactive-population', 'ea-inactivity-change', 'ea-employment-change', 'ea-inactivity'],
         'Eurostat', 'LFS_MAIN_INDICATORS', '2026-12-11', '2026-12-11T11:00:00+01:00',
         'https://ec.europa.eu/eurostat/web/labour-market',
         'Official EU-LFS calendar confirms the December 11 release date without a time. Approx. 11:00 Europe/Luxembourg time (about 10:00 London) uses Eurostat’s first daily data-service refresh; datasets also refresh at 23:00 Europe/Luxembourg, so publication may occur in that later window. https://ec.europa.eu/eurostat/fr/web/user-guides/data-browser/api-data-access/api-introduction'),
    ]
    for ids, source, family, day, stamp, url, evidence in approximate_groups:
        if day < now.date().isoformat() or datetime.fromisoformat(stamp) <= now:
            continue
        rows.extend(dict(metric_id=metric, metric=metric, source=source, family=family,
                         next_release_date=day, next_release_at=None,
                         release_deadline_at=stamp, status='success',
                         official_source=url, official_evidence=evidence + ' Verified 2026-12-10.',
                         release_time_kind='approximate', updated_at=now.isoformat())
                     for metric in ids)
    return rows


def apply_records(connection, rows):
    ensure_table(connection)
    archive_calendar(connection)
    columns = ('metric_id', 'metric', 'source', 'family', 'next_release_date', 'next_release_at',
               'release_deadline_at', 'status', 'official_source', 'official_evidence',
               'release_time_kind', 'updated_at')
    assignments = ','.join(f'{column}=excluded.{column}' for column in columns if column != 'metric_id')
    for row in rows:
        prior = connection.execute('SELECT next_release_date,next_release_at,status FROM calendar WHERE metric_id=?', (row['metric_id'],)).fetchone()
        # A provisional fallback must never displace an already confirmed future
        # event. Nor may date-only evidence erase a time confirmed for that day.
        if prior and prior[2] == 'success' and prior[0] and prior[0] >= row['updated_at'][:10] and prior[0] != row['next_release_date']:
            continue
        if prior and row['status'] == 'tentative' and prior[2] == 'success' and prior[0] and prior[0] >= row['updated_at'][:10]:
            continue
        if prior and not row['next_release_at'] and prior[0] == row['next_release_date'] and prior[1]:
            continue
        connection.execute(f"INSERT INTO calendar ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)}) ON CONFLICT(metric_id) DO UPDATE SET {assignments}",
                           tuple(row.get(column) for column in columns))
    archive_calendar(connection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=Path(__file__).with_name('economic_calendar.db'))
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    rows = verified_records()
    if args.apply:
        if not args.database.exists():
            parser.error('The target calendar database must already exist.')
        backup = args.database.with_name(args.database.name + '.before-verified-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f') + '.bak')
        # SQLite backup includes committed WAL content unlike a raw file copy.
        with sqlite3.connect(args.database) as original, sqlite3.connect(backup) as saved:
            original.backup(saved)
        with sqlite3.connect(args.database) as connection:
            apply_records(connection, rows)
    print(json.dumps({'applied': args.apply, 'database': str(args.database), 'records': rows}, indent=2))


if __name__ == '__main__':
    main()
