import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pit_research as research
from point_in_time_archive import archive_observation


class PointInTimeResearchTests(unittest.TestCase):
    def test_cutoff_and_archive_reject_late_or_wrong_month_consensus(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            source.write_text('source')
            cutoff = research.cutoff_for('2026-12-04T13:30:00Z')
            self.assertEqual(cutoff.isoformat(), '2026-12-04T01:00:00+00:00')
            base = dict(feature='current_consensus', value=100, target_month='2026-11',
                        reference_month='2026-11', published_at='2026-12-03T12:00:00Z', source_url='https://example.org')
            archive_observation(root / 'archive', source, base, '2026-12-04T01:01:00Z')
            self.assertNotIn('current_consensus', research.feature_snapshot(root / 'archive', '2026-11', cutoff))
            archive_observation(root / 'archive', source, {**base, 'reference_month': '2026-10'}, '2026-12-03T13:00:00Z')
            self.assertNotIn('current_consensus', research.feature_snapshot(root / 'archive', '2026-11', cutoff))

    def test_intervals_use_prior_errors_and_score_coverage(self):
        self.assertIsNone(research.interval_from_prior(100, [1] * 11))
        interval = research.interval_from_prior(100, list(range(1, 13)))
        self.assertEqual((interval['lower'], interval['upper']), (89, 111))
        result = {'forecasts': [{'target_month': '2026-11', 'release_at': '2026-12-04T13:30:00Z',
                                 'forecasts': {'consensus': {'value': 100, 'interval_80': interval}}}]}
        actual = dict(feature='first_print', target_month='2026-11', reference_month='2026-11',
                      published_at='2026-12-04T13:30:00Z', value=105)
        with patch.object(research, 'load_snapshot', return_value=[actual]):
            score = research.score_research(result, 'unused', '2026-12-05T00:00:00Z')
        self.assertEqual(score['models']['consensus']['interval_coverage'], 1)
        self.assertEqual(score['models']['consensus']['mae'], 5)

    def test_model_training_waits_for_captured_first_print(self):
        origins = []
        records = []
        for period in pd.period_range('2018-01', periods=62, freq='M'):
            month = str(period)
            release = (period + 1).start_time.tz_localize('UTC') + pd.Timedelta(days=6, hours=13)
            cutoff = research.cutoff_for(release.isoformat())
            origins.append(dict(target_month=month, release_at=release.isoformat()))
            common = dict(target_month=month, reference_month=month, source_url='https://example.org', source_sha256='a'*64)
            records.append(dict(common, feature='current_consensus', value=100., published_at=(cutoff-pd.Timedelta(days=1)).isoformat(), captured_at=(cutoff-pd.Timedelta(hours=1)).isoformat()))
            records.append(dict(common, feature='first_print', value=110., published_at=release.isoformat(), captured_at=(release+pd.Timedelta(hours=1)).isoformat()))
        def snapshot(_, cutoff):
            return [r for r in records if research.timestamp(r['published_at']) <= research.timestamp(cutoff)
                    and research.timestamp(r['captured_at']) <= research.timestamp(cutoff)]
        with patch.object(research, 'load_snapshot', side_effect=snapshot):
            result = research.run_research('unused', origins)['forecasts']
        self.assertNotIn('compact_lightgbm', result[59]['forecasts'])
        self.assertEqual(result[60]['training_rows'], 60)
        self.assertIn('compact_lightgbm', result[60]['forecasts'])


if __name__ == '__main__':
    unittest.main()
