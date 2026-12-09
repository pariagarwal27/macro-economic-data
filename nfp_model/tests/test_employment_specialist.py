import sys,unittest
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from research_employment_specialist import FEATURES,CALIBRATION_FEATURES,fit_specialist,predict,fit_calibration,calibrated_probability,choose
from rebuild_nfp_direction import training_rows

class EmploymentSpecialistTests(unittest.TestCase):
 def sample(self):
  rng=np.random.default_rng(17);x=pd.DataFrame(rng.normal(0,1,(90,len(FEATURES))),columns=FEATURES)
  x['adp_current_change']=100+x.adp_current_change*80
  x['ism_services_employment_latest']=50+x.ism_services_employment_latest*3
  x['ism_mfg_employment_latest']=50+x.ism_mfg_employment_latest*3
  x['current_consensus']=100.;x['baseScore']=.55
  x['target_actual']=.5*x.adp_current_change+20*(x.ism_services_employment_latest-50)+100+rng.normal(0,20,len(x))
  x['actualDirection']=np.where(x.target_actual>x.current_consensus,'Beat','Miss')
  x['release_date']=[str(d.date()) for d in pd.date_range('2010-01-01',periods=len(x),freq='MS')]
  x['target_month']=[str(d.to_period('M')-1) for d in pd.to_datetime(x.release_date)]
  return x

 def test_labor_signs_cannot_reverse(self):
  sample=self.sample();original=sample.copy(deep=True);model=fit_specialist(sample,True)
  origin=sample.iloc[[0]].copy();base=predict(model,origin)[0]
  for name in ['adp_current_change','ism_services_employment_latest']:
   stronger=origin.copy();stronger[name]+=5
   self.assertGreaterEqual(predict(model,stronger)[0],base-1e-9)
  pd.testing.assert_frame_equal(sample,original)
  calibration=fit_calibration(sample);base=calibrated_probability(calibration,origin)[0]
  for name in ['adp_current_surprise','ism_services_employment_latest','ism_services_employment_change']:
   stronger=origin.copy();stronger[name]+=5
   self.assertGreaterEqual(calibrated_probability(calibration,stronger)[0],base-1e-9)

 def test_unpublished_outcomes_cannot_change_fit(self):
  sample=self.sample();origin=sample.iloc[75]
  prior=training_rows(sample,origin);changed=sample.copy();changed.loc[75:,'target_actual']=-999999
  pd.testing.assert_frame_equal(prior,training_rows(changed,origin))
  a=fit_specialist(prior,True);b=fit_specialist(training_rows(changed,origin),True)
  np.testing.assert_allclose(a['coefficients'],b['coefficients'],atol=1e-12)

 def test_later_period_cannot_select_thresholds(self):
  with self.assertRaises(ValueError):choose(pd.DataFrame({'month':['2024-01']}))

if __name__=='__main__':unittest.main()
