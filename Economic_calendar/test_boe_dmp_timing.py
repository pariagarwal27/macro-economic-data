import unittest
from datetime import date
from unittest.mock import patch

import requests
import fetch_boe_calendar as boe


class DmpTimingTests(unittest.TestCase):
    def test_december_release_is_discovered_on_november_survey_page(self):
        class Today(date):
            @classmethod
            def today(cls):
                return cls(2026, 12, 4)
        url = f'{boe.BOE_BASE}/decision-maker-panel/2026/november-2026'
        def page(candidate, family=None):
            return dict(date=date(2026, 12, 4) if candidate == url else None,
                        release_time=None, release_at=None, source_url=candidate,
                        evidence='This monthly Decision Maker Panel data will be published on 4 December 2026.')
        with patch.object(boe, 'date', Today), \
                patch.object(boe, 'fetch_explicit_next_date_from_page', side_effect=page), \
                patch.object(boe, 'fetch_html', return_value='<rss><channel/></rss>'):
            result = boe.fetch_dmp_date()
        self.assertIsNotNone(result)
        self.assertEqual(result['source_url'], url)
        self.assertEqual(result['release_at'], '2026-12-04T09:30:00+00:00')

    def resolve(self, day=date(2099, 10, 30), time=None, feed=None):
        page = dict(date=day, release_time=time, release_at=None,
                    source_url=f'{boe.BOE_BASE}/decision-maker-panel/2099/october-2099',
                    evidence='Official publication date.')
        if time:
            page['release_at'] = boe.combine_date_time(day, time, 'Europe/London')
        with patch.object(boe, 'fetch_monthly_boE_page_date', return_value=page), \
                patch.object(boe, 'fetch_html', return_value=feed or '<rss><channel/></rss>'):
            return boe.fetch_dmp_date()

    def test_date_only_dmp_uses_verified_family_time_for_all_metrics(self):
        result = self.resolve()
        self.assertEqual(result['release_at'], '2099-10-30T09:30:00+00:00')
        self.assertIn('Expected', result['evidence'])
        records = [r for r in boe.build_results({'DMP': result}) if r['family'] == 'DMP']
        self.assertEqual(len(records), 6)
        self.assertTrue(all(r['next_release_at'] == result['release_at'] for r in records))

    def test_london_dst_is_recomputed_for_future_release_date(self):
        self.assertEqual(self.resolve(date(2099, 7, 3))['release_at'], '2099-07-03T09:30:00+01:00')

    def test_explicit_publication_time_wins(self):
        self.assertEqual(self.resolve(time='10:15')['release_time'], '10:15')
        self.assertEqual(self.resolve(time='10:15')['release_time_kind'], 'exact')

    def test_official_upcoming_event_confirms_time_before_rss_publication(self):
        page = dict(date=date(2099, 7, 3), release_at=None,
                    source_url=f'{boe.BOE_BASE}/decision-maker-panel/2099/june-2099', evidence='Official date.')
        events = '''<h3>Friday 3 July</h3><p><a href="/decision-maker-panel/2099/june-2099">Monthly Decision Maker Panel data - June 2099</a> (10.15am).</p>'''
        with patch.object(boe, 'fetch_html', return_value=events):
            result = boe.apply_dmp_release_time(page)
        self.assertEqual(result['release_at'], '2099-07-03T10:15:00+01:00')
        self.assertEqual(result['release_time_kind'], 'exact')
        self.assertIn('/events/upcoming-events', result['evidence'])

    def test_upcoming_event_cannot_borrow_time_from_another_link(self):
        page = dict(date=date(2099, 10, 30), release_at=None,
                    source_url=f'{boe.BOE_BASE}/decision-maker-panel/2099/october-2099', evidence='Official date.')
        events = '''<p><a href="/decision-maker-panel/2099/october-2099">DMP October</a></p>
        <p><a href="/monetary-policy-report/2099/october-2099">Report</a> (12pm).</p>'''
        with patch.object(boe, 'fetch_html', return_value=events):
            result = boe.apply_dmp_release_time(page)
        self.assertEqual(result['release_time'], '09:30')
        self.assertEqual(result['release_time_kind'], 'expected')

    def test_upcoming_event_accepts_exact_survey_title_when_boe_link_is_stale(self):
        page = dict(date=date(2099, 12, 4), release_at=None,
                    source_url=f'{boe.BOE_BASE}/decision-maker-panel/2099/november-2099', evidence='Official date.')
        events = '''<h3>Friday 4 December</h3><p><a href="/decision-maker-panel/2099/october-2099">Monthly Decision Maker Panel data - November 2099</a> (09.30am).</p>'''
        with patch.object(boe, 'fetch_html', return_value=events):
            result = boe.apply_dmp_release_time(page)
        self.assertEqual(result['release_time_kind'], 'exact')
        self.assertEqual(result['release_at'], '2099-12-04T09:30:00+00:00')

    def test_stale_event_date_cannot_confirm_a_rescheduled_publication(self):
        page = dict(date=date(2026,12,5), release_at=None,
                    source_url=f'{boe.BOE_BASE}/decision-maker-panel/2026/november-2026', evidence='Rescheduled date.')
        events = '''<h3>Friday 4 December</h3><p><a href="/decision-maker-panel/2026/november-2026">Monthly Decision Maker Panel data - November 2026</a> (10.15am).</p>'''
        with patch.object(boe,'fetch_html',return_value=events):
            result = boe.apply_dmp_release_time(page)
        self.assertEqual(result['release_time_kind'],'expected')
        self.assertEqual(result['release_time'],'09:30')

    def test_official_feed_updates_expected_wall_clock_without_borrowing_other_releases(self):
        feed = '''<rss><channel>
        <item><link>https://www.bankofengland.co.uk/decision-maker-panel/2099/september-2099</link><pubDate>Fri, 02 Oct 2099 10:00:00 +0100</pubDate></item>
        <item><link>https://www.bankofengland.co.uk/monetary-policy-report/2099/october-2099</link><pubDate>Fri, 30 Oct 2099 12:00:00 +0000</pubDate></item>
        </channel></rss>'''
        result = self.resolve(feed=feed)
        self.assertEqual(result['release_at'], '2099-10-30T10:00:00+00:00')
        self.assertIn(boe.BOE_BASE + '/rss/publications', result['evidence'])

    def test_feed_failure_keeps_verified_time(self):
        with patch.object(boe, 'fetch_html', side_effect=requests.ConnectionError('offline')):
            result = boe.apply_dmp_release_time(dict(date=date(2099, 10, 30), release_at=None, evidence='Date.'))
        self.assertEqual(result['release_at'], '2099-10-30T09:30:00+00:00')

    def test_matching_official_feed_entry_confirms_exact_time(self):
        feed = '''<rss><channel><item>
        <link>https://www.bankofengland.co.uk/decision-maker-panel/2099/october-2099</link>
        <pubDate>Fri, 30 Oct 2099 10:15:00 +0000</pubDate>
        </item></channel></rss>'''
        result = self.resolve(feed=feed)
        self.assertEqual(result['release_at'], '2099-10-30T10:15:00+00:00')
        self.assertEqual(result['release_time_kind'], 'exact')

    def test_malformed_feed_keeps_verified_time(self):
        self.assertEqual(self.resolve(feed='<html>Unavailable')['release_time'], '09:30')

    def test_no_announced_date_does_not_create_event(self):
        with patch.object(boe, 'fetch_monthly_boE_page_date', return_value=None), patch.object(boe, 'fetch_html', return_value='<html/>'):
            self.assertIsNone(boe.fetch_dmp_date())

    def test_events_can_announce_a_release_before_month_page_exists(self):
        events = '''<h3>Friday 8 January</h3><p><a href="/decision-maker-panel/2099/november-2099">Monthly Decision Maker Panel data - December 2099</a> (09.30am).</p>'''
        with patch.object(boe,'fetch_monthly_boE_page_date',return_value=None), patch.object(boe,'fetch_html',return_value=events):
            result = boe.fetch_dmp_date()
        self.assertEqual(result['release_at'],'2100-01-08T09:30:00+00:00')
        self.assertEqual(result['source_url'],f'{boe.BOE_BASE}/decision-maker-panel/2099/december-2099')

    def test_current_event_wins_over_a_later_month_page(self):
        page = dict(date=date(2100,1,8),release_at=None,
                    source_url=f'{boe.BOE_BASE}/decision-maker-panel/2099/december-2099',evidence='January date.')
        events = '''<h3>Friday 4 December</h3><p><a href="/decision-maker-panel/2099/november-2099">Monthly Decision Maker Panel data - November 2099</a> (09.30am).</p>'''
        with patch.object(boe,'fetch_monthly_boE_page_date',return_value=page), patch.object(boe,'fetch_html',return_value=events):
            result = boe.fetch_dmp_date()
        self.assertEqual(result['date'],date(2099,12,4))

    def test_stale_event_cannot_override_same_survey_rescheduling_in_discovery(self):
        page = dict(date=date(2099,12,5),release_at='2099-12-05T10:15:00+00:00',
                    release_time='10:15',source_url=f'{boe.BOE_BASE}/decision-maker-panel/2099/november-2099',evidence='Revised official date.')
        events = '''<h3>Friday 4 December</h3><p><a href="/decision-maker-panel/2099/november-2099">Monthly Decision Maker Panel data - November 2099</a> (09.30am).</p>'''
        with patch.object(boe,'fetch_monthly_boE_page_date',return_value=page), patch.object(boe,'fetch_html',return_value=events):
            result = boe.fetch_dmp_date()
        self.assertEqual(result['release_at'],'2099-12-05T10:15:00+00:00')


if __name__ == '__main__':
    unittest.main()
