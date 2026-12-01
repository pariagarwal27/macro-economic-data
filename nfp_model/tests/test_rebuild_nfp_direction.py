import sys
import unittest
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import rebuild_nfp_direction as r


class RebuildTests(unittest.TestCase):
    def data(self):
        rng = np.random.default_rng(42)
        n = 92
        data = pd.DataFrame(dict(target_month=pd.period_range('2000-01', periods=n, freq='M').astype(str),
            release_date=pd.date_range('2000-02-05', periods=n, freq='MS') + pd.Timedelta(days=4),
            current_consensus=100., target_actual=100 + rng.normal(0, 50, n)))
        data.release_date = data.release_date.dt.strftime('%Y-%m-%d')
        for f in r.FEATURES:
            if f not in data: data[f] = rng.normal(size=n)
        return data

    def test_future_perturbations_do_not_change_predictions_or_selection(self):
        data = self.data()
        before = r.replay(data, candidates=r.CANDIDATES[:2], start='2005-01')
        altered = data.copy()
        altered.loc[altered.target_month >= '2007-01', 'target_actual'] = -100000
        after = r.replay(altered, candidates=r.CANDIDATES[:2], start='2005-01')
        cols = ['target_month', 'selected', 'threshold', 'probability', 'prediction']
        pd.testing.assert_frame_equal(before.loc[before.target_month < '2007-01', cols].reset_index(drop=True),
                                      after.loc[after.target_month < '2007-01', cols].reset_index(drop=True))

    def test_same_release_and_unpublished_outcomes_excluded(self):
        data = self.data()
        data.loc[70, 'release_date'] = data.loc[71, 'release_date']
        train = r.training_rows(data, data.iloc[71])
        self.assertNotIn(70, train.index)
        self.assertTrue((pd.to_datetime(train.release_date, utc=True) < r.origin_cutoff(data.iloc[71])).all())

    def test_invalid_raw_value_masks_derived_changes(self):
        data = self.data()
        data['adp_current_change'] = np.nan
        data['adp_current_surprise'] = 99.
        repaired = r.repair_dependents(data)
        self.assertTrue(repaired.adp_current_surprise.isna().all())
        self.assertTrue(repaired.adp_vs_consensus.isna().all())


if __name__ == '__main__': unittest.main()
