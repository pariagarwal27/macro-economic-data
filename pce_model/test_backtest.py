import unittest
import numpy as np
import pandas as pd
from backtest import fisher, monthly_growth, component_forecast, GROUPS, bea_table


class BacktestTests(unittest.TestCase):
    def test_disjoint_spending_categories_reconcile_to_total_and_core(self):
        spend = bea_table('U20405').loc['2001':]
        for target, groups in [(1, GROUPS), (374, [g for g in GROUPS if not g[4]])]:
            gap = spend[[g[1] for g in groups]].sum(axis=1) - spend[target]
            self.assertLess(gap.abs().max(), 100.0)

    def test_fisher_matches_two_basket_formula(self):
        rates = np.array([1.0, -0.5])
        weights = np.array([0.3, 0.7])
        expected = 100 * (np.sqrt(np.dot(weights, 1 + rates / 100) /
                                   np.dot(weights, 1 / (1 + rates / 100))) - 1)
        self.assertAlmostEqual(fisher(rates, weights), expected, places=12)
        self.assertAlmostEqual(fisher(np.array([0.2, 0.2]), weights), 0.2, places=10)

    def test_missing_month_does_not_become_monthly_change(self):
        s = pd.Series([100.0, 102.0], index=pd.to_datetime(['2020-01-01', '2020-03-01']))
        self.assertTrue(np.isnan(monthly_growth(s).loc['2020-03-01']))

    def test_future_target_changes_cannot_change_forecast(self):
        idx = pd.date_range('2000-01-01', periods=150, freq='MS')
        x = pd.DataFrame({'cpi': np.sin(np.arange(150))}, index=idx)
        y = 0.2 + x.cpi * 0.6
        before = component_forecast(y, x, idx[130])
        y.loc[idx[130]:] = 999.0
        after = component_forecast(y, x, idx[130])
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
