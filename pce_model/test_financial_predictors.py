import unittest
import pandas as pd
from financial_predictors import deposit_series


class FinancialPredictorTests(unittest.TestCase):
    def test_deposit_regime_break_is_not_fabricated_as_change(self):
        i=pd.date_range('2020-01-01',periods=36,freq='MS')
        old=pd.Series(.1,index=i[i<'2021-04-01'])
        new=pd.Series(.4,index=i[i>='2021-04-01'])
        level,change,regime=deposit_series(old,new,i)
        self.assertTrue(pd.isna(change.loc['2021-04-01']))
        self.assertEqual(level.loc['2021-04-01'],.4)
        self.assertEqual(regime.loc['2021-04-01'],1)


if __name__=='__main__':unittest.main()
