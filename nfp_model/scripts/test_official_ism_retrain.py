"""Fixed LightGBM before/after data comparison; no threshold search or November."""
import argparse, hashlib, json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from rebuild_nfp_direction import training_rows, block_interval
from research_employment_specialist import metrics

ROOT=Path(__file__).resolve().parents[1]

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
 args.output.mkdir(parents=True,exist_ok=False)
 oldpath=ROOT/'results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv'
 old=pd.read_csv(oldpath);new=pd.read_csv(args.input,float_precision='round_trip')
 # CSV serialization must not change any non-ISM input or outcome.
 untouched=[c for c in old if not c.startswith(('ism_services','ism_mfg'))]
 pd.testing.assert_frame_equal(old[untouched],new[untouched],check_exact=True)
 saved=pd.read_csv(ROOT/'results/later_adp_breadth_correction.csv').sort_values('releaseDate')
 assert len(saved)==58 and new.target_month.max()<'2026-11' and old.target_month.max()<'2026-11'
 bundle=joblib.load(ROOT/'results/unified_main_nfp/model.joblib')
 features=bundle['features'];params=bundle['model'].get_params()
 records=[]
 for row in saved.itertuples():
  record=dict(month=row.month,actualDirection=row.actual,incumbent=row.fixed,consensus=row.current_consensus,actual=row.target_actual)
  for label,data in [('before',old),('after',new)]:
   origin=data[data.target_month==row.month].iloc[0];train=training_rows(data,origin)
   assert (train.target_month<row.month).all() and (train.release_date<origin.release_date).all()
   # Only configuration is reused from the production bundle, never fitted trees.
   model=LGBMClassifier(**params);model.fit(train[features].astype(float),(train.target_actual>train.current_consensus).astype(int))
   score=float(model.predict_proba(origin.to_frame().T[features].astype(float))[0,1])
   record[label+'Probability']=score;record[label+'Call']='Beat' if score>=.5 else 'Miss'
   record[label+'TrainingN']=len(train);record[label+'LastTrainingRelease']=str(train.release_date.max())
  # Preregistered isolated data correction: preserve all original Miss calls;
  # permit a new miss only when the official data changes the refit's direction.
  record['dataCorrection']='Miss' if row.fixed=='Miss' or record['beforeCall']=='Beat' and record['afterCall']=='Miss' else 'Beat'
  records.append(record)
 frame=pd.DataFrame(records);results={}
 early=frame[frame.month<'2024-01'];development=metrics(early,'dataCorrection');baseline=metrics(early,'incumbent')
 qualified=development['correct']>baseline['correct'] and development['missesCaught']>baseline['missesCaught'] and development['falseAlarms']<=baseline['falseAlarms']
 frame['selectedPolicy']=frame.dataCorrection if qualified else frame.incumbent
 for name,part in [('all58',frame),('earlier25',frame[frame.month<'2024-01']),('later33',frame[frame.month>='2024-01'])]:
  results[name]={col:metrics(part,col) for col in ['incumbent','beforeCall','afterCall','dataCorrection','selectedPolicy']}
 later=frame[frame.month>='2024-01'];a=results['later33'];promotion=qualified and a['dataCorrection']['correct']>a['incumbent']['correct'] and a['dataCorrection']['missesCaught']>a['incumbent']['missesCaught'] and a['dataCorrection']['falseAlarms']<=a['incumbent']['falseAlarms']
 summary=dict(results=results,developmentQualified=qualified,promotionQualified=bool(promotion),promoted=False,
  dataCorrectionGainCI95=block_interval((later.dataCorrection==later.actualDirection).astype(int)-(later.incumbent==later.actualDirection).astype(int)),
  protocol='Prior-only last 120 eligible outcomes; original production LightGBM parameters; fixed 0.5 cutoff; no November; overlay preserves all incumbent Miss calls. Selection uses earlier25 only.',
  sourceSha256=hashlib.sha256(args.input.read_bytes()).hexdigest(),
  limitations=['Reused diagnostic sample, not untouched holdout.','Before/after refits isolate the ISM data change; they do not reproduce the archived full hybrid.','Other reconstructed inputs and consensus retain their existing historical verification limits.'])
 frame.to_csv(args.output/'all58.csv',index=False);(args.output/'summary.json').write_text(json.dumps(summary,indent=2))
 training=training_rows(new,pd.Series({'target_month':'2026-10','release_date':'2026-11-06'}))
 fitted=LGBMClassifier(**params).fit(training[features].astype(float),(training.target_actual>training.current_consensus).astype(int))
 joblib.dump(dict(model=fitted,features=features,threshold=.5,status='research_only_not_promoted',training_end=str(training.release_date.max())),args.output/'challenger.joblib')
 print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
