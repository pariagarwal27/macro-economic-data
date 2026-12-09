import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from contextlib import closing

import refresh_dmp_calendar as refresh


class DmpScheduleRefreshTests(unittest.TestCase):
    def test_new_schedule_updates_all_six_and_archives_previous_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'calendar.db'
            def result(day, month):
                return dict(date=day, release_at=f'{day.isoformat()}T09:30:00+00:00',
                            release_time_kind='exact', evidence='Official events page.',
                            source_url=f'https://www.bankofengland.co.uk/decision-maker-panel/2026/{month}-2026')
            refresh.refresh_schedule(database, fetch=lambda: result(date(2026, 12, 4), 'november'))
            corrected = result(date(2026,12,4),'november')
            corrected['release_at'] = '2026-12-04T10:15:00+00:00'
            refresh.refresh_schedule(database,fetch=lambda: corrected)
            refresh.refresh_schedule(database, fetch=lambda: result(date(2027, 1, 8), 'december'))
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM calendar WHERE family='DMP' AND next_release_date='2027-01-08'").fetchone()[0], 6)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM calendar_history WHERE family='DMP' AND next_release_date='2026-12-04'").fetchone()[0], 6)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM calendar_history WHERE next_release_at='2026-12-04T09:30:00+00:00'").fetchone()[0],0)

    def test_missing_or_failed_source_preserves_confirmed_schedule(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'calendar.db'
            result = dict(date=date(2026, 12, 4), release_at='2026-12-04T09:30:00+00:00',
                          source_url='https://www.bankofengland.co.uk/decision-maker-panel/2026/november-2026',
                          evidence='Official date.', release_time_kind='exact')
            refresh.refresh_schedule(database, fetch=lambda: result)
            fallback = dict(result, release_at='2026-12-04T10:15:00+00:00', release_time_kind='expected')
            refresh.refresh_schedule(database, fetch=lambda: fallback)
            self.assertEqual(refresh.refresh_schedule(database, fetch=lambda: None)['status'], 'retained')
            with self.assertRaises(RuntimeError):
                refresh.refresh_schedule(database, fetch=lambda: (_ for _ in ()).throw(RuntimeError('offline')))
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM calendar WHERE next_release_at='2026-12-04T09:30:00+00:00'").fetchone()[0], 6)


if __name__ == '__main__':
    unittest.main()
