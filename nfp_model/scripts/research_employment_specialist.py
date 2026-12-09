"""Fixed ADP/ISM payroll-level challengers; November is not read or fitted."""
from pathlib import Path
import argparse,hashlib,json
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit,logit
from rebuild_nfp_direction import training_rows,block_interval

ROOT=Path(__file__).resolve().parents[1]
FEATURES=['adp_current_change','adp_current_surprise','adp_change_from_previous',
 'ism_services_employment_latest','ism_services_employment_change',
 'ism_mfg_employment_latest','ism_mfg_employment_change',
 'initial_claims_4week_change','continuing_claims_4week_change','jolts_hires_change','average_previous_3_months']
MARGINS=(0.,25.,50.,75.)
CALIBRATION_FEATURES=['adp_current_surprise','ism_services_employment_latest','ism_services_employment_change',
 'ism_mfg_employment_change','current_consensus','continuing_claims_4week_change']

def calibration_design(frame):
 values=frame[CALIBRATION_FEATURES].astype(float).to_numpy()
 center=np.array([0,50,0,0,100,0]);scale=np.array([100,5,3,3,100,100])
 z=np.clip((np.where(np.isfinite(values),values,center)-center)/scale,-5,5)
 return np.column_stack([np.ones(len(frame)),z])

def fit_calibration(prior):
 x=calibration_design(prior);y=(prior.actualDirection=='Beat').to_numpy(float)
 offset=logit(prior.baseScore.clip(.001,.999).to_numpy())
 def objective(beta):
  s=offset+x@beta
  return float(np.logaddexp(0,s).sum()-y@s+2*beta@beta),x.T@(expit(s)-y)+4*beta
 fitted=minimize(objective,np.zeros(x.shape[1]),jac=True,method='L-BFGS-B',
  bounds=[(None,None)]+[(0,None)]*4+[(None,0)]*2)
 if not fitted.success:raise RuntimeError(fitted.message)
 return dict(coefficients=fitted.x.tolist(),features=CALIBRATION_FEATURES,trainingN=len(prior))

def calibrated_probability(model,frame):
 return expit(logit(frame.baseScore.clip(.001,.999).to_numpy())+calibration_design(frame)@np.array(model['coefficients']))

def design(frame,center,scale):
 values=frame[FEATURES].astype(float).to_numpy()
 missing=~np.isfinite(values)
 z=np.clip((np.where(missing,center,values)-center)/scale,-5,5)
 return np.column_stack([np.ones(len(frame)),z,missing.astype(float)])

def fit_specialist(train,robust=True):
 values=train[FEATURES].astype(float)
 center=values.median().fillna(0).to_numpy()
 scale=(values.quantile(.75)-values.quantile(.25)).replace(0,1).fillna(1).to_numpy()
 x=design(train,center,scale);y=train.target_actual.to_numpy(float)/100
 positive={f for f in FEATURES if not f.startswith(('initial_','continuing_'))}
 bounds=[(None,None)]+[(0,None) if f in positive else (None,0) for f in FEATURES]+[(None,None)]*len(FEATURES) if robust else None
 def objective(beta):
  residual=x@beta-y
  if robust:
   gradient=np.clip(residual,-1,1)
   loss=np.where(np.abs(residual)<=1,.5*residual**2,np.abs(residual)-.5)
  else:gradient=residual;loss=.5*residual**2
  penalty=2.*np.sum(beta[1:]**2)
  grad=x.T@gradient+np.r_[0,4*beta[1:]]
  return float(loss.sum()+penalty),grad
 start=np.zeros(x.shape[1]);start[0]=float(np.median(y))
 solution=minimize(objective,start,jac=True,bounds=bounds,method='L-BFGS-B',options={'maxiter':2000,'ftol':1e-11})
 if not solution.success:raise RuntimeError(solution.message)
 return dict(kind='monotonic_huber' if robust else 'ridge_level',center=center.tolist(),scale=scale.tolist(),
             coefficients=solution.x.tolist(),features=FEATURES,trainingN=len(train),lastTrainingRelease=str(train.release_date.max()))

def predict(model,frame):return (design(frame,np.array(model['center']),np.array(model['scale']))@np.array(model['coefficients']))*100

def metrics(frame,column):
 miss=frame.actualDirection=='Miss';called=frame[column]=='Miss';correct=int((frame[column]==frame.actualDirection).sum())
 return dict(n=len(frame),correct=correct,accuracy=correct/len(frame),missesCaught=int((miss&called).sum()),
             misses=int(miss.sum()),falseAlarms=int((~miss&called).sum()),
             balancedAccuracy=float(((miss&called).sum()/miss.sum()+((~miss)&(~called)).sum()/(~miss).sum())/2))

def choose(early):
 if (early.month>='2024-01').any():raise ValueError('Later test releases cannot select a policy')
 incumbent=metrics(early,'incumbent');candidates=[];active=[]
 for kind in ['monotonic_huber','ridge_level','employment_calibration']:
  for margin in ((.35,.45,.50,.55,.60,.65,.70) if kind=='employment_calibration' else MARGINS):
   copy=early.copy();trigger=copy[kind]<margin if kind=='employment_calibration' else copy[kind]<copy.consensus-margin
   copy['candidate']=np.where((copy.incumbent=='Beat')&trigger,'Miss',copy.incumbent)
   score=metrics(copy,'candidate')
   flips=int((copy.candidate!=copy.incumbent).sum())
   if flips:active.append((score['correct'],score['balancedAccuracy'],kind,margin,score,flips))
   if flips and score['correct']>=incumbent['correct'] and score['missesCaught']>=incumbent['missesCaught']:
    candidates.append((score['balancedAccuracy'],score['correct'],margin,kind,score))
 best_active=max(active,key=lambda r:(r[0],r[1],-r[3] if r[2]=='employment_calibration' else r[3])) if active else None
 active_result=dict(kind=best_active[2],margin=best_active[3],earlier25=best_active[4],overrides=best_active[5]) if best_active else None
 if not candidates:return dict(kind='monotonic_huber',margin=None,rejectedActive=active_result,reason='No active earlier-25 candidate met incumbent accuracy and miss recall; retain incumbent')
 best=max(candidates,key=lambda r:(r[0],r[1],-r[2] if r[3]=='employment_calibration' else r[2],r[3]=='monotonic_huber'))
 return dict(kind=best[3],margin=best[2],earlier25=best[4],rejectedActive=active_result,reason='Selected only on the earlier 25; settings frozen before later 33')

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--input',type=Path);args=parser.parse_args()
 args.output.mkdir(parents=True,exist_ok=False)
 source=args.input or ROOT/'results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv'
 digest=hashlib.sha256(source.read_bytes()).hexdigest();data=pd.read_csv(source,**({'float_precision':'round_trip'} if args.input else {}))
 if data.target_month.max()>='2026-11':raise ValueError('November and later must not enter this experiment')
 saved=pd.read_csv(ROOT/'results/later_adp_breadth_correction.csv').sort_values('releaseDate')
 assert len(saved)==58 and (saved.month<'2026-11').all()
 records=[]
 calibration_data=data.merge(saved[['month','actual','frozen_beat_score']],left_on='target_month',right_on='month',validate='one_to_one').rename(columns={'actual':'actualDirection','frozen_beat_score':'baseScore'})
 development=calibration_data[calibration_data.month<'2024-01']
 frozen_calibration=fit_calibration(development)
 for row in saved.itertuples():
  origin=data[data.target_month==row.month].iloc[0];train=training_rows(data,origin)
  assert len(train)>=60 and (train.release_date<origin.release_date).all() and (train.target_month<origin.target_month).all()
  assert origin.target_actual==row.target_actual and origin.current_consensus==row.current_consensus
  record=dict(month=row.month,releaseDate=row.releaseDate,actual=float(origin.target_actual),consensus=float(origin.current_consensus),
              actualDirection=row.actual,incumbent=row.fixed,trainingN=len(train),lastTrainingRelease=str(train.release_date.max()))
  calibration_current=calibration_data[calibration_data.month==row.month]
  prior=calibration_data[calibration_data.release_date<origin.release_date]
  record['employment_calibration']=float('nan')
  if len(prior)>=12:
   calibration=frozen_calibration if row.month>='2024-01' else fit_calibration(prior)
   record['employment_calibration']=float(calibrated_probability(calibration,calibration_current)[0])
  for kind,robust in [('monotonic_huber',True),('ridge_level',False)]:
   model=fit_specialist(train,robust);record[kind]=float(predict(model,origin.to_frame().T)[0])
  records.append(record)
 frame=pd.DataFrame(records)
 selection=choose(frame[frame.month<'2024-01'])
 active=selection.get('rejectedActive')
 if active:
  trigger=frame[active['kind']]<active['margin'] if active['kind']=='employment_calibration' else frame[active['kind']]<frame.consensus-active['margin']
  frame['activeChallenger']=np.where((frame.incumbent=='Beat')&trigger,'Miss',frame.incumbent)
 if selection['margin'] is None:frame['candidate']=frame.incumbent
 else:
  trigger=frame[selection['kind']]<selection['margin'] if selection['kind']=='employment_calibration' else frame[selection['kind']]<frame.consensus-selection['margin']
  frame['candidate']=np.where((frame.incumbent=='Beat')&trigger,'Miss',frame.incumbent)
 summary=dict(selection=selection,results={})
 for label,part in [('all58',frame),('earlier25',frame[frame.month<'2024-01']),('later33',frame[frame.month>='2024-01'])]:
  summary['results'][label]=dict(incumbent=metrics(part,'incumbent'),candidate=metrics(part,'candidate'),
   activeChallenger=metrics(part,'activeChallenger') if active else None,
   correctGains=int(((part.incumbent!=part.actualDirection)&(part.candidate==part.actualDirection)).sum()),
   correctLosses=int(((part.incumbent==part.actualDirection)&(part.candidate!=part.actualDirection)).sum()),
   numericMae={k:float(abs(part[k]-part.actual).mean()) for k in ['consensus','monotonic_huber','ridge_level']})
 later=frame[frame.month>='2024-01'];gain=(later.candidate==later.actualDirection).astype(int)-(later.incumbent==later.actualDirection).astype(int)
 summary['later33AccuracyGainCI95']=block_interval(gain)
 a=summary['results']['later33'];summary['promotionQualified']=bool(a['candidate']['correct']>a['incumbent']['correct'] and a['candidate']['missesCaught']>a['incumbent']['missesCaught'] and a['candidate']['falseAlarms']<=a['incumbent']['falseAlarms'])
 summary.update(sourceSha256=digest,trainingDataEnd=str(data.target_month.max()),
  employmentAvailability={f:int(data[f].notna().sum()) for f in FEATURES if 'ism_' in f},
  limitations=['All 58 were repeatedly inspected previously; the later 33 are a reused diagnostic, not an untouched holdout.',
   'November outcome, snapshot, and features were not read for fitting, selection or scoring.',
   'Missing employment history is imputed from earlier training rows with explicit missing flags; values are not fabricated.',
   'No live model is modified by this research script.'])
 final=training_rows(data,pd.Series({'target_month':'2026-10','release_date':'2026-11-06'}))
 artifact=fit_calibration(calibration_data) if selection['kind']=='employment_calibration' else fit_specialist(final,selection['kind']=='monotonic_huber')
 artifact.update(selection=selection,status='qualified_research_challenger' if summary['promotionQualified'] else 'research_only_not_promoted',
                 sourceSha256=digest,target='beat probability offset calibration' if selection['kind']=='employment_calibration' else 'first-release NFP level in thousands; then compare with contemporaneous consensus')
 (args.output/'calibration-artifact.json').write_text(json.dumps(dict(model=fit_calibration(calibration_data),developmentModel=frozen_calibration,
  status='research_only_not_promoted',threshold=active['margin'] if active and active['kind']=='employment_calibration' else None),indent=2)+'\n')
 (args.output/'artifact.json').write_text(json.dumps(artifact,indent=2)+'\n')
 frame.to_csv(args.output/'all58.csv',index=False);(args.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
 assert hashlib.sha256(source.read_bytes()).hexdigest()==digest
 print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
