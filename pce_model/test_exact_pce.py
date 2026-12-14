import unittest
import numpy as np
import pandas as pd
from exact_pce import rounded_bin, decide, fast_forecast, policy_candidates
from backtest import component_forecast, design
from adaptive_exact import choose_expert


class ExactTests(unittest.TestCase):
    def test_adaptive_uses_only_supplied_past_hits(self):
        history=np.array([[2,3],[2,3],[2,3]])
        actual=np.array([3,3,3])
        prediction,expert=choose_expert(history,actual,[2,3],window=24,baseline_bonus=1)
        self.assertEqual((prediction,expert),(3,1))
        prediction,expert=choose_expert(history,np.array([2,2,2]),[2,3],window=24,baseline_bonus=1)
        self.assertEqual((prediction,expert),(2,0))
    def test_published_rounding_boundaries(self):
        for x,expected in [(0.249,2),(.25,3),(-.25,-3),(-.049,0),(.05,1)]:
            self.assertEqual(rounded_bin(x),expected)

    def test_kernel_decision_targets_bin_mass(self):
        dates=pd.date_range('2010-01-01',periods=48,freq='MS')
        history=pd.DataFrame({'prediction':.24,'actual':.28},index=dates)
        policy=dict(kind='kernel',window=120,bandwidth=.015)
        self.assertEqual(decide(history,.24,pd.Timestamp('2014-01-01'),policy),3)

    def test_future_outcomes_cannot_change_exact_decision(self):
        dates=pd.date_range('2010-01-01',periods=72,freq='MS')
        history=pd.DataFrame({'prediction':.24,'actual':.28},index=dates)
        date=dates[50]
        for policy in policy_candidates():
            before=decide(history,.24,date,policy)
            history2=history.copy();history2.loc[date:,'actual']=999
            self.assertEqual(before,decide(history2,.24,date,policy))

    def test_fast_component_estimator_matches_existing_estimator(self):
        idx=pd.date_range('2001-01-01',periods=180,freq='MS')
        x=pd.DataFrame({'source':np.sin(np.arange(180))*.1},index=idx)
        x.iloc[80:84]=np.nan
        y=pd.Series(.2+.5*np.cos(np.arange(180)),index=idx)
        f=design(y,x)
        for pos in [100,150,179]:
            a=fast_forecast(y.to_numpy(),f.to_numpy(),pos)
            b=component_forecast(y,x,idx[pos],features=f)
            self.assertAlmostEqual(a,b,places=12)


if __name__=='__main__':unittest.main()
