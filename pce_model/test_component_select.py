import unittest
import numpy as np
import pandas as pd
from component_select import choose_methods
from revised_pce import micro_panel


class ComponentSelectionTests(unittest.TestCase):
    def test_selection_uses_only_historical_squared_error(self):
        rows=[]
        for date,a,b in [('2013-01-01',0,2),('2013-02-01',3,2),('2019-01-01',0,999)]:
            for method,value in [('incumbent',a),('individual_mean12',b)]:
                rows.append(dict(date=date,line=50,method=method,prediction=value,actual=0))
        frame=pd.DataFrame(rows)
        selected,_=choose_methods(frame,expected_n=2)
        self.assertEqual(selected[50],'individual_mean12') # MSE=4 versus4.5; MAE favors incumbent.
        frame.loc[frame.date>='2019-01-01','actual']=1e9
        self.assertEqual(choose_methods(frame,expected_n=2)[0],selected)

    def test_ties_keep_incumbent_and_incomplete_validation_fails(self):
        frame=pd.DataFrame([dict(date='2013-01-01',line=50,method=m,prediction=1,actual=0)
                            for m in ['iw_mean12','incumbent']])
        self.assertEqual(choose_methods(frame,expected_n=1)[0][50],'incumbent')
        frame.loc[0,'prediction']=np.nan
        with self.assertRaises(ValueError):choose_methods(frame,expected_n=1)

    def test_published_parts_match_existing_combination(self):
        y=np.random.default_rng(3).normal(.2,.1,(65,4))
        for ar in [False,True]:
            combined,w,individual,pooled=micro_panel(y,np.ones(4,bool),ar,return_parts=True)
            old,oldw=micro_panel(y,np.ones(4,bool),ar)
            np.testing.assert_allclose(combined,old,equal_nan=True)
            np.testing.assert_allclose(w,oldw,equal_nan=True)
            np.testing.assert_allclose(combined[25:],(w*individual+(1-w)*pooled)[25:])
            changed=y.copy();changed[50:]=999
            other=micro_panel(changed,np.ones(4,bool),ar,return_parts=True)
            for a,b in zip((combined,w,individual,pooled),other):
                np.testing.assert_allclose(a[49],b[49],equal_nan=True)

if __name__=='__main__':unittest.main()
