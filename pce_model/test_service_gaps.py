import unittest
import numpy as np
import pandas as pd
from service_gaps import constrained_blend, bounded_bridge, seasonal_wedge, medical_substitute


class ServiceGapTests(unittest.TestCase):
    def test_blend_does_not_see_present_or_future_pce(self):
        x=np.sin(np.arange(200));z=np.cos(np.arange(200));y=.3*x+.7*z
        before=constrained_blend(y,x,z,150)
        y[150:]=999
        self.assertEqual(before,constrained_blend(y,x,z,150))
        self.assertAlmostEqual(before,.3*x[150]+.7*z[150])

    def test_trend_slope_is_bounded_and_past_only(self):
        x=np.arange(200,dtype=float);y=x*5
        before=bounded_bridge(y,x,150)
        y[150:]=-999
        self.assertEqual(before,bounded_bridge(y,x,150))

    def test_seasonal_wedge_excludes_current_pce(self):
        idx=pd.date_range('2001-01-01',periods=200,freq='MS')
        x=np.ones(200);y=np.ones(200)*2
        before=seasonal_wedge(y,x,idx,150)
        y[150:]=999
        self.assertEqual(before,seasonal_wedge(y,x,idx,150))

    def test_medical_outage_never_uses_target_or_outside_health(self):
        tree={180:{'parent_line':179},181:{'parent_line':179},179:{'parent_line':173},
              174:{'parent_line':173},173:{'parent_line':172},172:{'parent_line':151},
              151:{'parent_line':None},224:{'parent_line':151}}
        value,donors,parent=medical_substitute(180,{180:np.nan,181:np.nan,174:.2,224:99},
                                              {180:10,181:10,174:20,224:100},tree)
        self.assertAlmostEqual(value,.2);self.assertEqual(donors,[174]);self.assertEqual(parent,173)


if __name__=='__main__':unittest.main()
