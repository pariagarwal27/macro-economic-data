import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from backtest_weather_cps import attach_lagged_weather


class WeatherTimingTests(unittest.TestCase):
    def test_uses_previous_month_only_if_previously_released(self):
        data = pd.DataFrame([
            {'target_month':'2025-09', 'release_date':'2025-11-20'},
            {'target_month':'2025-10', 'release_date':'2025-12-16'},
            {'target_month':'2025-11', 'release_date':'2025-12-16'},
        ])
        weather = pd.DataFrame([
            {'reference_month':'2025-09', 'weather_short_hours_thousands':10, 'weather_absent_thousands':20},
            {'reference_month':'2025-10', 'weather_short_hours_thousands':30, 'weather_absent_thousands':40},
            {'reference_month':'2025-11', 'weather_short_hours_thousands':50, 'weather_absent_thousands':60},
        ])
        result = attach_lagged_weather(data, weather)
        self.assertEqual(result.loc[1, 'weather_absent_lag1'], 20)
        self.assertTrue(pd.isna(result.loc[2, 'weather_absent_lag1']))


if __name__ == '__main__':
    unittest.main()
