"""Regressions for official year rollover and publisher announcement fallbacks."""
import unittest
import sqlite3
from datetime import date, datetime, timezone
from unittest.mock import patch

import fetch_fred_calendar as bls
import fetch_boe_calendar as boe
import fetch_pmi_calendar as pmi
import refresh_verified_schedules as refresh
import fetch_ecb_calendar as ecb
import fetch_nyfed_sce_philly_spf_calendar as ny
import merge_all_calendars as merge


class MissingScheduleRecoveryTests(unittest.TestCase):
    def test_bls_annual_rows_keep_family_and_publication_clock(self):
        html = '''<table><tr><th>Date</th><th>Time</th><th>Release</th></tr>
        <tr><td>Tuesday, January 05, 2027</td><td>10:00 AM</td><td>Job Openings and Labor Turnover Survey for November 2026</td></tr>
        <tr><td>Friday, January 08, 2027</td><td>08:30 AM</td><td>Employment Situation for December 2026</td></tr>
        <tr><td>Friday, January 08, 2027</td><td>10:00 AM</td><td>State Employment and Unemployment for December 2026</td></tr></table>'''
        result = bls.parse_bls_annual_schedule(html, 'official', now=datetime(2026, 12, 10, tzinfo=timezone.utc))
        self.assertEqual(result['Employment Situation']['next_release_at'], '2027-01-08T08:30:00-05:00')
        self.assertEqual(result['JOLTS']['next_release_at'], '2027-01-05T10:00:00-05:00')
        result = bls.parse_bls_annual_schedule(html, 'official', now=datetime(2027, 1, 8, 14, tzinfo=timezone.utc))
        self.assertNotIn('Employment Situation', result)

    def test_ism_services_verified_announcement_expires_at_publication(self):
        result = pmi.ism_announced_services_fallback(now=datetime(2026, 12, 10, tzinfo=timezone.utc))
        self.assertEqual(result['us-ism-services-pmi']['next_release_at'], '2027-01-07T10:00:00-05:00')
        self.assertEqual(pmi.ism_announced_services_fallback(now=datetime(2027, 1, 7, 15, tzinfo=timezone.utc)), {})

    def test_dmp_official_project_date_preserves_tentative_and_unknown_time(self):
        html = '<h6>Next data release – 8th January 2099 (Tentative)</h6><p>Other publication 1 January 2099</p>'
        with patch.object(boe, 'fetch_html', return_value=html):
            result = boe.fetch_dmp_project_schedule()
        self.assertEqual(result['date'], date(2099, 1, 8))
        self.assertEqual(result['status'], 'tentative')
        self.assertIsNone(result['release_at'])
        rows = boe.build_results({'DMP': result})
        self.assertTrue(all(row['status'] == 'tentative' for row in rows if row['family'] == 'DMP'))

    def test_dmp_does_not_convert_an_old_published_date_into_next_schedule(self):
        with patch.object(boe, 'fetch_html', return_value='<h6>Next data release – 8th January 2020 (Tentative)</h6>'):
            self.assertIsNone(boe.fetch_dmp_project_schedule())

    def test_ias_verified_date_only_announcement_expires_after_day(self):
        result = boe.ias_verified_announcement(today=date(2026, 12, 10))
        self.assertEqual(result['date'], date(2026, 12, 11))
        self.assertIsNone(result['release_at'])
        self.assertEqual(boe.ias_verified_announcement(today=date(2026, 12, 12)), None)

    def test_ias_uses_verified_announcement_when_sitemap_has_no_candidate(self):
        class Today(date):
            @classmethod
            def today(cls):
                return cls(2026, 12, 10)
        with patch.object(boe, 'date', Today), patch.object(boe, 'discover_future_release_from_sitemap', return_value={'date': None, 'status': 'not_announced'}):
            result = boe.fetch_ias_date()
            self.assertEqual(result['date'], date(2026, 12, 11))
            self.assertEqual(result['release_deadline_at'], '2026-12-11T09:30:00+00:00')
            self.assertEqual(result['release_time_kind'], 'approximate')

    def test_targeted_verified_refresh_preserves_other_rows_and_tentative_status(self):
        conn = sqlite3.connect(':memory:')
        refresh.ensure_table(conn)
        conn.execute("INSERT INTO calendar(metric_id,next_release_date,status) VALUES('unrelated','2099-01-01','success')")
        rows = refresh.verified_records(now=datetime(2026, 12, 10, tzinfo=timezone.utc))
        refresh.apply_records(conn, rows)
        self.assertEqual(conn.execute("SELECT next_release_at FROM calendar WHERE metric_id='us-nfp'").fetchone()[0], '2027-01-08T08:30:00-05:00')
        self.assertEqual(conn.execute("SELECT next_release_at,status FROM calendar WHERE metric_id='uk-dmp-wage-exp-1y'").fetchone(), (None, 'tentative'))
        self.assertEqual(conn.execute("SELECT next_release_at,release_deadline_at,release_time_kind FROM calendar WHERE metric_id='uk-inflation-exp-1y'").fetchone(), (None, '2026-12-11T09:30:00+00:00', 'approximate'))
        self.assertEqual(conn.execute("SELECT next_release_at,release_deadline_at,release_time_kind FROM calendar WHERE metric_id='us-cleveland-median-cpi'").fetchone(), (None, '2026-12-10T08:30:00-05:00', 'approximate'))
        self.assertEqual(conn.execute("SELECT next_release_at,release_deadline_at,release_time_kind FROM calendar WHERE metric_id='ea-inactivity'").fetchone(), (None, '2026-12-11T11:00:00+01:00', 'approximate'))
        self.assertEqual(conn.execute("SELECT next_release_date FROM calendar WHERE metric_id='unrelated'").fetchone()[0], '2099-01-01')
        self.assertEqual(refresh.verified_records(now=datetime(2027, 1, 9, tzinfo=timezone.utc)), [])
        conn.close()

    def test_ecb_explicit_exception_date_is_recovered_without_inventing_time(self):
        result = ecb.wage_tracker_verified_announcement(now=datetime(2026, 12, 10, tzinfo=timezone.utc))
        self.assertEqual(result['next_release'], '2026-12-18')
        self.assertIsNone(result['next_release_at'])
        self.assertIsNone(ecb.wage_tracker_verified_announcement(now=datetime(2026, 12, 19, tzinfo=timezone.utc)))

    def test_nyfed_cmd_csv_core_schedule_ignores_other_survey_modules(self):
        data = '''Date,Product,URL
12/21/2026,SCE Labor Market Survey: Data update,/microeconomics/sce/labor
1/8/2027 11:00,Survey of Consumer Expectations: Press release and data update,/microeconomics/sce
1/19/2027 11:00,SCE Household Spending Survey: Data update,/microeconomics/sce/household-spending
2/8/2027 11:00,Survey of Consumer Expectations: Press release and data update,/microeconomics/sce
'''
        result = ny.parse_cmd_sce_calendar(data, now=datetime(2026, 12, 10, tzinfo=timezone.utc))
        self.assertEqual(result['date'], '2027-01-08')
        self.assertEqual(result['release_at'], '2027-01-08T11:00:00-05:00')
        result = ny.parse_cmd_sce_calendar(data, now=datetime(2027, 1, 8, 16, tzinfo=timezone.utc))
        self.assertEqual(result['date'], '2027-02-08')

    def test_nyfed_cmd_csv_without_clock_does_not_invent_a_time(self):
        result = ny.parse_cmd_sce_calendar('Date,Product,URL\n1/8/2099,Survey of Consumer Expectations: Press release and data update,/microeconomics/sce')
        self.assertEqual(result['date'], '2099-01-08')
        self.assertIsNone(result['release_at'])

    def test_normal_merge_recovers_rollover_and_nyfed_after_fetcher_failure(self):
        now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        catalog = [{'id': key, 'name': key, 'source': 'test'} for key in ('us-nfp', 'us-nyfed-sce-1y', 'uk-dmp-wage-exp-1y')]
        complete = merge.complete_catalog([], catalog)
        rows = merge.overlay_verified_announcements(complete, now=now)
        by_id = {row['metric_id']: row for row in rows}
        self.assertEqual(len(rows), len(catalog))
        self.assertEqual(by_id['us-nfp']['next_release_at'], '2027-01-08T08:30:00-05:00')
        self.assertEqual(by_id['us-nyfed-sce-1y']['next_release_at'], '2027-01-08T11:00:00-05:00')
        self.assertEqual(by_id['uk-dmp-wage-exp-1y']['release_status'], 'tentative')
        self.assertIsNone(by_id['uk-dmp-wage-exp-1y']['next_release_at'])
        broken = {**complete[0], 'error': 'provider timeout'}
        self.assertNotIn('error', merge.overlay_verified_announcements([broken], now=now)[0])

    def test_normal_merge_preserves_fresh_publisher_schedule_and_expires_fallback(self):
        current = {'metric_id': 'us-nfp', 'next_release': '2027-01-09',
                   'next_release_at': '2027-01-09T09:00:00-05:00', 'release_status': 'success',
                   'official_source': 'revised official date'}
        self.assertEqual(merge.overlay_verified_announcements([current], now=datetime(2026, 12, 10, tzinfo=timezone.utc)), [current])
        stale = {**current, 'next_release': '2026-12-04', 'next_release_at': '2026-12-04T08:30:00-05:00'}
        self.assertEqual(merge.overlay_verified_announcements([stale], now=datetime(2027, 1, 9, tzinfo=timezone.utc)), [stale])
        fixed = merge.overlay_verified_announcements([stale], now=datetime(2026, 12, 10, tzinfo=timezone.utc))[0]
        self.assertEqual(fixed['next_release'], '2027-01-08')


if __name__ == '__main__':
    unittest.main()
