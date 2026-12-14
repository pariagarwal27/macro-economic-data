import unittest
import numpy as np
from tax_travel import inverse_error_blend


class TaxTravelTests(unittest.TestCase):
    def test_combination_ignores_current_and_future_actuals(self):
        a=np.ones(100);b=np.zeros(100);y=np.zeros(100)
        value,weight=inverse_error_blend(a,b,y,70)
        y[70:]=999;a[71:]=-999
        self.assertEqual((value,weight),inverse_error_blend(a,b,y,70))
        self.assertEqual(weight,0)

    def test_zero_error_tie_uses_half_weights(self):
        a=np.zeros(100);b=np.zeros(100);y=np.zeros(100)
        a[70]=2;b[70]=4
        value,weight=inverse_error_blend(a,b,y,70)
        self.assertEqual(value,3);self.assertEqual(weight,.5)

    def test_missing_history_retains_reference(self):
        a=np.ones(100);b=np.zeros(100);y=np.zeros(100);a[65]=np.nan
        self.assertEqual(inverse_error_blend(a,b,y,70),(0.,0.))


if __name__=='__main__':unittest.main()
