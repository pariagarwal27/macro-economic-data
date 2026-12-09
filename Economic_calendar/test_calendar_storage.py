import sqlite3
import unittest
import tempfile
import io
from pathlib import Path
from contextlib import redirect_stdout, closing
from unittest.mock import patch
from db import load_calendar_to_db as loader
from merge_all_calendars import normalize_record

class CalendarStorageTests(unittest.TestCase):
    def test_retry_only_load_cannot_replace_hourly_dmp_correction_with_cached_exact_time(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'calendar.db'
            with closing(sqlite3.connect(database)) as connection, connection:
                loader.ensure_table(connection)
                connection.execute("INSERT INTO calendar(metric_id,source,family,next_release_date,next_release_at,status,official_source,release_time_kind) VALUES('uk-dmp-wage-exp-1y','BoE','DMP','2026-12-04','2026-12-04T10:15:00+00:00','success','november','exact')")
            cached = dict(metric_id='uk-dmp-wage-exp-1y',source='BoE',family='DMP',next_release='2026-12-04',next_release_at='2026-12-04T09:30:00+00:00',status='success',official_source='november',release_time_kind='exact')
            with patch.object(loader,'DB_PATH',database), patch.object(loader,'load_payload',return_value=({},[cached])), patch.dict('os.environ',{'CALENDAR_PRESERVE_DMP_SCHEDULES':'1'}), redirect_stdout(io.StringIO()):
                loader.main()
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT next_release_at FROM calendar WHERE metric_id='uk-dmp-wage-exp-1y'").fetchone()[0],'2026-12-04T10:15:00+00:00')

    def test_expected_dmp_fallback_cannot_replace_confirmed_exact_time(self):
        prior = dict(metric_id='uk-dmp-wage-exp-1y',next_release_date='2026-12-04',next_release_at='2026-12-04T10:15:00+00:00',release_time_kind='exact',official_source='official-november',official_evidence='Exact announcement')
        incoming = dict(prior,status='success',next_release_at='2026-12-04T09:30:00+00:00',release_time_kind='expected')
        self.assertEqual(loader.retain_confirmed_schedule(incoming,prior)['next_release_at'],prior['next_release_at'])
        incoming['release_time_kind']='exact'
        self.assertEqual(loader.retain_confirmed_schedule(incoming,prior)['next_release_at'],incoming['next_release_at'])

    def test_missing_or_older_dmp_snapshot_cannot_erase_newer_schedule(self):
        prior = dict(next_release_date='2027-01-08',next_release_at='2027-01-08T09:30:00+00:00',official_source='December survey',release_time_kind='exact',status='success')
        for incoming in [dict(metric_id='uk-dmp-wage-exp-1y',next_release_date=None,status='not_found'),
                         dict(metric_id='uk-dmp-wage-exp-1y',next_release_date='2026-12-04',official_source='November survey',status='success')]:
            self.assertEqual(loader.retain_confirmed_schedule(incoming,prior)['next_release_at'],prior['next_release_at'])

    def test_fetch_failure_keeps_last_confirmed_schedule_and_marks_it_stale(self):
        prior = {'metric_id':'us-cpi','next_release_date':'2026-10-14','next_release_at':'2026-10-14T08:30:00-04:00','official_source':'https://www.bls.gov/cpi/','official_evidence':'Confirmed schedule','updated_at':'2026-10-06T12:00:00Z'}
        failed = {'metric_id':'us-cpi','status':'source_error','next_release_date':None,'next_release_at':None}
        retained = loader.retain_confirmed_schedule(failed,prior)
        self.assertEqual(retained['next_release_at'],prior['next_release_at'])
        self.assertEqual(retained['status'],'source_error')
        self.assertEqual(retained['updated_at'],prior['updated_at'])

    def test_deadline_survives_merge_and_storage_without_becoming_exact(self):
        record = normalize_record('Special US Macro', {'metric_id':'us-sticky-cpi','next_release_date':'2026-10-14','release_deadline_at':'2026-10-14T11:00:00-04:00','release_time_kind':'by'})
        stored = loader.normalize(record)
        self.assertIsNone(stored['next_release_at'])
        self.assertEqual(stored['release_deadline_at'], '2026-10-14T11:00:00-04:00')
        self.assertEqual(stored['release_time_kind'], 'by')

    def test_refresh_keeps_previous_scheduled_event(self):
        db = sqlite3.connect(':memory:')
        loader.ensure_table(db)
        db.execute("INSERT INTO calendar(metric_id,next_release_date,next_release_at,status) VALUES ('us-cpi','2026-10-06','2026-10-06T08:30:00-04:00','official_date')")
        loader.archive_calendar(db)
        loader.archive_calendar(db)
        self.assertEqual(db.execute('SELECT metric_id,next_release_date FROM calendar_history').fetchall(), [('us-cpi','2026-10-06')])
        db.close()

if __name__ == '__main__': unittest.main()
