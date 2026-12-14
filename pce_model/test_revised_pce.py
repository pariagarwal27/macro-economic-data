import unittest
import numpy as np
from revised_pce import iw_weight,micro_panel,source_override

class RevisedTests(unittest.TestCase):
    def test_weight_favors_lower_error(self):
        self.assertAlmostEqual(iw_weight(1.,9.),.9)
        self.assertEqual(iw_weight(0.,9.),1.)
        self.assertEqual(iw_weight(9.,0.),0.)

    def test_forecast_does_not_read_current_or_future_prices(self):
        rng=np.random.default_rng(11);y=rng.normal(.2,.08,(90,6))
        for ar in [False,True]:
            before=micro_panel(y,np.ones(6,bool),ar)[0][60].copy()
            changed=y.copy();changed[60:]=999
            after=micro_panel(changed,np.ones(6,bool),ar)[0][60]
            np.testing.assert_allclose(before,after,atol=1e-12,rtol=0)

    def test_revised_source_routing(self):
        self.assertEqual(source_override(184,'2020-01-01'),'PCU622---622---')
        self.assertEqual(source_override(269,'2020-01-01'),'PCU5221105221103')
        self.assertEqual(source_override(268,'2021-01-01'),'HISTORY')
        self.assertIsNone(source_override(268,'2020-12-01'))

if __name__=='__main__':unittest.main()
