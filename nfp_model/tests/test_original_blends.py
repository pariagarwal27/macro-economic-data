import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from evaluate_original_blends import evaluate


class BlendTests(unittest.TestCase):
    def test_adaptive_weight_uses_only_prior_outcomes(self):
        dates = pd.date_range('2021-01-01', periods=26, freq='MS')
        data = pd.DataFrame({'target_month': dates.strftime('%Y-%m'),
                             'release_date': (dates + pd.Timedelta(days=6)).strftime('%Y-%m-%d'),
                             'actual': [100.] * 26, 'consensus': [100.] * 26,
                             'original_lightgbm': [120.] * 26})
        first, _ = evaluate(data)
        changed = data.copy()
        changed.loc[20:, 'actual'] = 120.
        second, _ = evaluate(changed)
        self.assertEqual(first.loc[20, 'adaptive_weight'], second.loc[20, 'adaptive_weight'])
        self.assertEqual(first.loc[20, 'adaptive_weight'], 0.)
        self.assertEqual(first.loc[0, 'adaptive_prior_months'], 0)


if __name__ == '__main__':
    unittest.main()
