"""Post-mortem research. November is excluded from fitting and model selection."""
import hashlib,json,sys,sqlite3
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression,QuantileRegressor,Ridge

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'nfp_model/scripts'))
from rebuild_nfp_direction import training_rows,block_interval

OUT=ROOT/'data/reports/nfp-failure-2026-11'
OUT.mkdir(parents=True,exist_ok=True)
matrix=ROOT/'nfp_model/results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv'
digest=hashlib.sha256(matrix.read_bytes()).hexdigest()
data=pd.read_csv(matrix)
assert data.target_month.max()<'2026-11'
data['adp_vs_consensus']=data.adp_current_change-data.current_consensus
bundle=joblib.load(ROOT/'nfp_model/results/unified_main_nfp/model.joblib')
saved=pd.read_csv(ROOT/'nfp_model/results/later_adp_breadth_correction.csv').sort_values('releaseDate')
features=bundle['features']
labor=['adp_vs_consensus','ism_services_employment_latest','ism_services_employment_change',
       'initial_claims_4week_change','continuing_claims_4week_change','jolts_hires_change','current_consensus']
live=json.loads((OUT/'final-pre-release-forecast.json').read_text())
values=live['payload']['features'];x=pd.DataFrame([{f:values.get(f,np.nan) for f in features}]).astype(float)
prob=float(bundle['model'].predict_proba(x)[0,1])
assert abs(prob-live['payload']['correctionTrace']['baseScore'])<1e-10
contrib=bundle['model'].booster_.predict(x,pred_contrib=True)[0]
contributions=[dict(feature=f,value=values.get(f),logOddsContribution=float(v)) for f,v in zip(features,contrib[:-1])]
(OUT/'classifier-contributions.json').write_text(json.dumps(dict(baseProbability=prob,biasLogOdds=float(contrib[-1]),features=sorted(contributions,key=lambda r:-abs(r['logOddsContribution']))),indent=2))
numeric_bundle=joblib.load(ROOT/'nfp_model/results/numeric_companion_2026-12-03/model.joblib')
numeric_x=pd.DataFrame([{f:values.get(f,np.nan) for f in numeric_bundle['features']}]).astype(float)
numeric_surprise=float(numeric_bundle['model'].predict(numeric_x)[0])
assert abs(numeric_surprise+values['current_consensus']-live['payload']['numericEstimate']['estimateK'])<1e-9
numeric_parts=numeric_bundle['model'].booster_.predict(numeric_x,pred_contrib=True)[0]
numeric_usage=dict(zip(numeric_bundle['features'],map(int,numeric_bundle['model'].booster_.feature_importance(importance_type='split'))))
(OUT/'numeric-contributions.json').write_text(json.dumps(dict(predictedSurpriseK=numeric_surprise,biasK=float(numeric_parts[-1]),
 featureSplitCounts=numeric_usage,contributions=sorted([dict(feature=f,value=values.get(f),contributionK=float(v))
 for f,v in zip(numeric_bundle['features'],numeric_parts[:-1])],key=lambda r:-abs(r['contributionK']))),indent=2)+'\n')

with sqlite3.connect((ROOT/'nfp_model/data/databases/nfp_new.sqlite3').as_uri()+'?mode=ro',uri=True) as con:
 adp_rows=pd.read_sql('select * from adp_industry_first_release',con)
adp_pivot=adp_rows.pivot(index='reference_month',columns='sector',values='value')
adp_dates=adp_rows.groupby('reference_month').release_date.max().to_dict()
def sector_vector(values,consensus,employment,claims):
 v=np.array(list(values.values()),float);positive=v[v>0]
 return [float((v>0).mean()),sum(values.get(s,0) for s in ['construction','manufacturing','trade_transportation_utilities','professional_business_services'])/1000,
         float(v.sum()/1000-consensus),float(np.sort(positive)[-3:].sum()/positive.sum()) if positive.sum() else 0,
         (values.get('financial_activities',0)+values.get('leisure_hospitality',0))/1000,employment,claims]
sector_history=[]
for month,group in adp_pivot.dropna().iterrows():
 match=data[data.target_month==month]
 if match.empty:continue
 h=match.iloc[0]
 if adp_dates[month]>=h.release_date:continue
 sector_history.append(dict(month=month,release_date=h.release_date,beat=int(h.target_actual>h.current_consensus),
  x=sector_vector(group.to_dict(),h.current_consensus,h.ism_services_employment_latest,h.continuing_claims_4week_change)))

def make_labor():
 return make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),RobustScaler(),LogisticRegression(C=.1,max_iter=2000))
def make_numeric(kind):
 estimator=QuantileRegressor(quantile=.5,alpha=1,solver='highs') if kind=='median' else Ridge(alpha=1000)
 return make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),RobustScaler(),estimator)

records=[]
for row in saved.itertuples():
 origin=data[data.target_month==row.month].iloc[0]
 train=training_rows(data,origin)
 assert len(train)>=60 and train.release_date.max()<origin.release_date
 y=(train.target_actual>train.current_consensus).astype(int)
 origin_x=origin[features].astype(float).to_frame().T
 balanced=clone(bundle['model']).set_params(class_weight='balanced')
 balanced.fit(train[features].astype(float),y)
 balanced_probability=float(balanced.predict_proba(origin_x)[0,1])
 positive={'adp_current_surprise','adp_change_from_previous','ism_mfg_employment_latest','ism_mfg_employment_change','ism_services_employment_latest','ism_services_employment_change'}
 negative={'initial_claims_4week_change','continuing_claims_4week_change','initial_claims_weekly_change','continuing_claims_weekly_change'}
 constrained=clone(bundle['model']).set_params(monotone_constraints=[1 if f in positive else -1 if f in negative else 0 for f in features])
 constrained.fit(train[features].astype(float),y)
 constrained_probability=float(constrained.predict_proba(origin_x)[0,1])
 model=make_labor().fit(train[labor].astype(float),y)
 labor_probability=float(model.predict_proba(origin[labor].astype(float).to_frame().T)[0,1])
 record=dict(month=row.month,releaseDate=row.releaseDate,actual=float(origin.target_actual),consensus=float(origin.current_consensus),
             actualDirection=row.actual,archivedHybrid=row.fixed,balanced='Beat' if balanced_probability>=.5 else 'Miss',
             labor='Beat' if labor_probability>=.5 else 'Miss',laborFilter='Miss' if row.fixed=='Beat' and labor_probability<=.4 else row.fixed,
             constrained='Beat' if constrained_probability>=.5 else 'Miss',
             sectorConcentration=row.fixed,
             trainingN=len(train),lastTrainingRelease=train.release_date.max())
 sector_prior=[r for r in sector_history if r['month']<row.month and r['release_date']<row.releaseDate]
 sector_current=next((r for r in sector_history if r['month']==row.month),None)
 if sector_current and len(sector_prior)>=12 and len({r['beat'] for r in sector_prior})==2:
  sector_model=make_labor().fit(np.array([r['x'] for r in sector_prior]),[r['beat'] for r in sector_prior])
  sector_p=float(sector_model.predict_proba(np.array([sector_current['x']]))[0,1])
  if row.fixed=='Beat' and sector_p<=.4:record['sectorConcentration']='Miss'
 for kind in ['median','ridge']:
  reg=make_numeric(kind).fit(train[labor].astype(float),train.target_actual-train.current_consensus)
  record[kind]=float(origin.current_consensus+reg.predict(origin[labor].astype(float).to_frame().T)[0])
 records.append(record)
frame=pd.DataFrame(records)
assert len(frame)==58
def metrics(part):
 result={}
 for name in ['archivedHybrid','balanced','labor','laborFilter','constrained','sectorConcentration']:
  miss=part.actualDirection=='Miss';called=part[name]=='Miss'
  result[name]=dict(correct=int((part[name]==part.actualDirection).sum()),n=len(part),accuracy=float((part[name]==part.actualDirection).mean()),
                    missesCaught=int((miss&called).sum()),misses=int(miss.sum()),falseAlarms=int((~miss&called).sum()))
 result['numeric']={name:dict(maeThousands=float(abs(part[name]-part.actual).mean()),biasThousands=float((part[name]-part.actual).mean())) for name in ['consensus','median','ridge']}
 return result
summary={name:metrics(part) for name,part in [('all58',frame),('earlier25',frame[frame.month<'2024-01']),('later33',frame[frame.month>='2024-01'])]}
# Fixed earlier-period selection; later diagnostics are not used to select parameters.
earlier=frame[frame.month<'2024-01']
selected=min(['median','ridge'],key=lambda k:abs(earlier[k]-earlier.actual).mean())
final=data.dropna(subset=['target_actual','current_consensus']).tail(120)
latest=make_labor().fit(final[labor].astype(float),(final.target_actual>final.current_consensus).astype(int))
live_x=pd.DataFrame([{f:values.get(f,np.nan) for f in labor}]).astype(float)
posthoc=dict(laborBeatProbability=float(latest.predict_proba(live_x)[0,1]),note='Designed after seeing November; this is a post-hoc diagnostic, not a new pre-release prediction.')
sector_model=make_labor().fit(np.array([r['x'] for r in sector_history]),[r['beat'] for r in sector_history])
live_sector=sector_vector(live['payload']['adpIndustry']['values'],values['current_consensus'],values['ism_services_employment_latest'],values['continuing_claims_4week_change'])
posthoc['sectorConcentrationBeatProbability']=float(sector_model.predict_proba(np.array([live_sector]))[0,1])
posthoc['sectorTrainingReleases']=len(sector_history)
for kind in ['median','ridge']:
 reg=make_numeric(kind).fit(final[labor].astype(float),final.target_actual-final.current_consensus)
 posthoc[kind+'EstimateThousands']=float(values['current_consensus']+reg.predict(live_x)[0])
summary.update(selectedNumericByEarlier25=selected,novemberPosthoc=posthoc,sourceSha256=digest,
 limitations=['All 58 historical releases have already been inspected; no untouched holdout.',
 'Reconstructed feature matrix has conditional historical vintages. November outcome never enters fitting or selection.',
 'Balanced-tree and labor models are new candidates, not exact replays of the archived corrected model.',
 'No candidate is promoted by this script.'])
later=frame[frame.month>='2024-01']
summary['selectedNumericLater33ImprovementCI95Thousands']=block_interval(abs(later.consensus-later.actual)-abs(later[selected]-later.actual))
frame.to_csv(OUT/'candidate-replay-58.csv',index=False)
(OUT/'candidate-results.json').write_text(json.dumps(summary,indent=2)+'\n')
assert hashlib.sha256(matrix.read_bytes()).hexdigest()==digest
print(json.dumps(summary,indent=2))
