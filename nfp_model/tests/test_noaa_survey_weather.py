import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from backtest_noaa_survey_weather import merge_inputs


class NOAAWeatherTimingTests(unittest.TestCase):
    def test_masks_weather_when_reference_week_ends_at_or_after_cutoff_day(self):
        data = pd.DataFrame([{'target_month': '2024-10', 'release_date': '2024-11-01'},
                             {'target_month': '2024-11', 'release_date': '2024-11-08'}])
        weather = pd.DataFrame([
            {'target_month':'2024-10', 'week_end':'2024-10-12', 'snow_mm':1, 'precip_mm':2, 'cold_days':3, 'near_coast_hurricane_count':1, 'near_coast_hurricane_max_wind_knots':80},
            {'target_month':'2024-11', 'week_end':'2024-11-09', 'snow_mm':1, 'precip_mm':2, 'cold_days':3, 'near_coast_hurricane_count':1, 'near_coast_hurricane_max_wind_knots':80},
        ])
        result=merge_inputs(data, weather)
        self.assertEqual(result.loc[0,'snow_mm'],1)
        self.assertTrue(pd.isna(result.loc[1,'snow_mm']))
        self.assertTrue(pd.isna(result.loc[1,'near_coast_hurricane_count']))


if __name__=='__main__': unittest.main()
