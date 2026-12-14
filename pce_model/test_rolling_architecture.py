import unittest
import numpy as np
from rolling_architecture import rolling_choice, fit_macro


class RollingArchitectureTests(unittest.TestCase):
    def test_selection_ignores_present_and_future_errors(self):
        actual=np.zeros(100)
        a=np.zeros(100); b=np.ones(100)
        values=np.column_stack([a,b])
        first=rolling_choice(values,actual,70,window=60)
        values[70:]=1e8; actual[70:]=-1e8
        self.assertEqual(first,rolling_choice(values,actual,70,window=60))
        self.assertEqual(first,0)

    def test_incomplete_candidate_cannot_win(self):
        pred=np.column_stack([np.ones(100),np.zeros(100)])
        pred[45,1]=np.nan
        self.assertEqual(rolling_choice(pred,np.zeros(100),70,60),0)

    def test_ties_retain_incumbent(self):
        self.assertEqual(rolling_choice(np.zeros((100,3)),np.zeros(100),70,60),0)

    def test_macro_fit_does_not_read_current_or_future_targets(self):
        x=np.arange(200,dtype=float).reshape(-1,1)
        y=np.arange(200,dtype=float)/100
        first=fit_macro(y,x,150)
        y[150:]=1e9
        self.assertAlmostEqual(first,fit_macro(y,x,150))


if __name__=='__main__':unittest.main()
