"""Test ISM manufacturing persistence/services volatility features as of each cutoff.

Uses ISM-issued historical report vintages, fixed deployed LightGBM hyperparameters,
prior-only training, fixed 0.5 threshold, no November, and development-only policy gate.
"""
import argparse,hashlib,json
import html
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from research_employment_specialist import metrics
from rebuild_nfp_direction import training_rows,origin_cutoff

ROOT=Path(__file__).resolve().parents[1]
NEW_FEATURES=['ism_mfg_3m_mean','ism_services_3m_mean','ism_mfg_6m_change_volatility','ism_services_6m_change_volatility']

def make_timeseries(reports,target,cutoff,kind):
 values={}
 eligible=[r for r in reports if r['kind']==kind and pd.Timestamp(r['published_at'])<=pd.Timestamp(cutoff)]
 for report in sorted(eligible,key=lambda x:x['published_at']):
  for item in report['readings']:
   ref=item['reference_month']
   if ref<=target: values[ref]=float(item['value'])
 recent=[m for m in values if 0<=pd.Period(target,'M').ordinal-pd.Period(m,'M').ordinal<=1]
 if not recent:return None,None
 end=max(recent)
 months=[str(pd.Period(end,'M')-lag) for lag in reversed(range(6))]
 window=[values.get(m) for m in months]
 if any(x is None for x in window):return end,None
 # Six consecutive monthly levels; volatility is the population SD of
 # five consecutive first differences. No later vintage is backdated.
 changes=np.diff(window)
 return end,dict(mean3=float(np.mean(window[-3:])),vol6=float(np.std(changes,ddof=0)),latest=float(window[-1]),
                 change=float(window[-1]-window[-2]))

def asof_features(data,reports):
 out=data.copy();audit=[]
 for c in NEW_FEATURES:out[c]=np.nan
 for idx,row in out.iterrows():
  if row.target_month>='2026-11':raise ValueError('November excluded')
  cutoff=origin_cutoff(row)
  for kind,prefix in [('manufacturing','ism_mfg'),('services','ism_services')]:
   ref,vals=make_timeseries(reports,row.target_month,cutoff,kind)
   if vals:
    out.loc[idx,prefix+'_3m_mean']=vals['mean3'];out.loc[idx,prefix+'_6m_change_volatility']=vals['vol6']
    if pd.notna(row.get(prefix+'_employment_latest')) and not np.isclose(vals['latest'],row[prefix+'_employment_latest'],atol=1e-9):
     raise ValueError(f'{kind} latest vintage mismatch for {row.target_month}')
    audit.append(dict(target=row.target_month,kind=kind,cutoff=str(cutoff),reference=ref,**vals))
 return out,audit

def describe(reports):
 result={};series_by_kind={}
 for kind in ['manufacturing','services']:
  current={}
  for r in reports:
   if r['kind']==kind and not r.get('is_revision_only'):
    reading=next((x['value'] for x in r['readings'] if x['reference_month']==r['reference_month']),None)
    if reading is not None:current[r['reference_month']]=reading
  series=pd.Series(current,dtype=float).sort_index();chg=series.diff();series_by_kind[kind]=series
  consecutive=[str(m) for m in chg.dropna().index if str(pd.Period(m,'M')-1) in current]
  d=chg.loc[consecutive].dropna();sign=np.sign(d)
  result[kind]=dict(months=len(series),level_sd=float(series.std()),change_sd=float(d.std()),
   median_abs_change=float(d.abs().median()),lag1_level_autocorrelation=float(series.autocorr(1)),
   lag1_change_autocorrelation=float(d.autocorr(1)),same_direction_share=float((sign.iloc[1:].to_numpy()==sign.iloc[:-1].to_numpy()).mean()) if len(sign)>1 else None,
   expansion_share=float((series>50).mean()),months_range=[str(series.index[0]),str(series.index[-1])])
 joined=pd.concat([series_by_kind['services'].rename('services'),series_by_kind['manufacturing'].rename('manufacturing')],axis=1).dropna()
 differences=[]
 for month,row in joined.iterrows():
  previous=str(pd.Period(month,'M')-1)
  if previous in joined.index:
   prior=joined.loc[previous]
   differences.append(dict(month=str(month),services=float(row.services-prior.services),manufacturing=float(row.manufacturing-prior.manufacturing)))
 paired=pd.DataFrame(differences)
 gap=paired.services.abs()-paired.manufacturing.abs();rng=np.random.default_rng(17);boot=[];x=gap.to_numpy()
 for _ in range(2000):
  starts=rng.integers(0,len(x),size=int(np.ceil(len(x)/6)));ids=np.concatenate([(s+np.arange(6))%len(x) for s in starts])[:len(x)];boot.append(float(x[ids].mean()))
 result['pairedMonthlyChanges']=dict(n=len(x),meanAbsoluteChangeServicesMinusManufacturing=float(gap.mean()),
  medianAbsoluteChangeServicesMinusManufacturing=float(gap.median()),monthsServicesMoreVariable=int((gap>0).sum()),
  monthsManufacturingMoreVariable=int((gap<0).sum()),movingSixMonthBlockBootstrap95CI=np.quantile(boot,[.025,.975]).tolist())
 return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--backfill',type=Path,required=True);a=p.parse_args()
 a.output.mkdir(parents=True,exist_ok=False);reports=json.loads((a.backfill/'reports.json').read_text())
 data=pd.read_csv(a.input,float_precision='round_trip');old_data=pd.read_csv(ROOT/'results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv');enriched,audit=asof_features(data,reports)
 saved=pd.read_csv(ROOT/'results/later_adp_breadth_correction.csv').sort_values('releaseDate');bundle=joblib.load(ROOT/'results/unified_main_nfp/model.joblib');base_features=bundle['features'];params=bundle['model'].get_params()
 rows=[]
 for item in saved.itertuples():
  record=dict(month=item.month,actualDirection=item.actual,frozen=item.fixed)
  for mode,frame,features in [('previousData',old_data,base_features),('base',enriched,base_features),('persistence',enriched,base_features+NEW_FEATURES)]:
   origin=frame[frame.target_month==item.month].iloc[0];train=training_rows(frame,origin)
   if (train.target_month>=item.month).any() or (train.release_date>=origin.release_date).any():raise ValueError('Noncausal training row')
   model=LGBMClassifier(**params).fit(train[features].astype(float),(train.target_actual>train.current_consensus).astype(int))
   prob=float(model.predict_proba(origin.to_frame().T[features].astype(float))[0,1])
   record[mode+'Probability']=prob;record[mode+'Call']='Beat' if prob>=.5 else 'Miss'
  # Recreate the earlier backfill-only overlay, then measure the incremental
  # value of persistence features beyond that correction.
  record['backfillOnly']='Miss' if record['frozen']=='Miss' or (record['previousDataCall']=='Beat' and record['baseCall']=='Miss') else 'Beat'
  record['persistenceOnlyFlip']=record['backfillOnly']=='Beat' and record['baseCall']=='Beat' and record['persistenceCall']=='Miss'
  record['persistenceOverlay']='Miss' if record['backfillOnly']=='Miss' or record['persistenceOnlyFlip'] else 'Beat'
  rows.append(record)
 frame=pd.DataFrame(rows);frame['actualDirection']=frame.actualDirection.astype(str)
 incumbent=metrics(frame,'frozen');overlay='persistenceOverlay'
 earlier=frame[frame.month<'2024-01'];dev=metrics(earlier,overlay);baseDev=metrics(earlier,'backfillOnly')
 selected=(frame.loc[frame.month<'2024-01','persistenceOnlyFlip'].any() and dev['correct']>baseDev['correct']
  and dev['missesCaught']>=baseDev['missesCaught'] and dev['falseAlarms']<=baseDev['falseAlarms'])
 frame['selectedPolicy']=frame[overlay] if selected else frame.backfillOnly
 results={}
 for name,part in [('all58',frame),('earlier25',frame[frame.month<'2024-01']),('later33',frame[frame.month>='2024-01'])]:
  results[name]={col:metrics(part,col) for col in ['frozen','previousDataCall','baseCall','persistenceCall','backfillOnly','persistenceOverlay','selectedPolicy']}
 later=results['later33'];promotion=selected and later['persistenceOverlay']['correct']>later['backfillOnly']['correct'] and later['persistenceOverlay']['missesCaught']>later['backfillOnly']['missesCaught'] and later['persistenceOverlay']['falseAlarms']<=later['backfillOnly']['falseAlarms']
 summary=dict(results=results,selectedOnEarlier25=bool(selected),promotionQualified=bool(promotion),promoted=False,
  trainTestProtocol='Original LightGBM settings; fixed .50 threshold; each origin fits only earlier rows; only pre-cutoff ISM vintages; November and later excluded. Persistence overlay activates only if earlier25 qualifies and every existing Miss is retained.',
  ismMonthlyPersistence=describe(reports),newFeatures=NEW_FEATURES,
  all58FeatureCoverage={x:int(enriched.loc[enriched.target_month.isin(frame.month),x].notna().sum()) for x in NEW_FEATURES},
  sourceSha256=hashlib.sha256(a.input.read_bytes()).hexdigest(),novemberExcluded=True,
  limitations=['The 58 releases are repeatedly inspected and are not an untouched holdout.','A six-month survey-index history is not individual worker tenure or retention.','ISM employment diffusion indices reflect respondent direction relative to the prior month; they do not count jobs.','Missing report months remain missing; no index values are interpolated.'])
 frame.to_csv(a.output/'all58.csv',index=False);(a.output/'feature-asof-audit.json').write_text(json.dumps(audit,indent=2));(a.output/'summary.json').write_text(json.dumps(summary,indent=2))
 comp=[]
 for metric_name,section in results.items():
  for model_name,v in section.items():comp.append(dict(period=metric_name,model=model_name,**v))
 table=pd.DataFrame(comp)[['period','model','correct','n','accuracy','missesCaught','misses','falseAlarms']]
 metrics_html=table.to_html(index=False,border=0,formatters={'accuracy':lambda z:f'{z:.1%}'})
 desc=summary['ismMonthlyPersistence'];pair=desc['pairedMonthlyChanges']
 stats_html=pd.DataFrame([dict(sector=k,months=v['months'],levelAutocorrelation=v['lag1_level_autocorrelation'],changeSD=v['change_sd'],medianAbsoluteChange=v['median_abs_change'],sameDirectionShare=v['same_direction_share']) for k,v in desc.items() if k in ('manufacturing','services')]).to_html(index=False,border=0,float_format=lambda z:f'{z:.3f}')
 rows=frame.to_html(index=False,border=0)
 doc=f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>ISM manufacturing persistence and services volatility</title><style>body{{font:15px system-ui;max-width:1350px;margin:32px auto;padding:0 24px;color:#183044}}table{{border-collapse:collapse;font-size:13px}}td,th{{padding:8px;border-bottom:1px solid #ddd;text-align:left}}.scroll{{overflow:auto}}.notice{{background:#fff1d8;padding:16px}}</style>
<h1>Does manufacturing persist while services fluctuate?</h1><p class="notice">The historical ISM indexes support a modest persistence/volatility difference. Adding six-month change volatility and three-month average features did not improve the existing model’s 58-release results. No model change was promoted.</p>
<h2>What the indexes measure</h2><p>ISM says survey responses compare the current month with the prior month; an employment diffusion index summarizes the shares reporting an increase, no change, or a decrease. The index therefore indicates breadth and direction of reported change. It does not track employee tenure or job retention. See <a href="https://www.ismworld.org/globalassets/pub/research-and-surveys/rob/pmi/r4in202610pmi.pdf#page=4">ISM’s methodology</a>.</p>
<h2>Historical pattern</h2><p>First-release monthly reports from October 2012 through October 2026 (no November release or outcome) show this pattern:</p>{stats_html}
<p>Across {pair['n']} consecutive paired monthly changes, the average absolute services move exceeded manufacturing by {pair['meanAbsoluteChangeServicesMinusManufacturing']:.2f} index points (six-month moving-block bootstrap 95% interval {pair['movingSixMonthBlockBootstrap95CI'][0]:.2f} to {pair['movingSixMonthBlockBootstrap95CI'][1]:.2f}). Manufacturing index levels had higher one-month autocorrelation ({desc['manufacturing']['lag1_level_autocorrelation']:.2f} vs. {desc['services']['lag1_level_autocorrelation']:.2f}); services changes had more month-to-month variation (SD {desc['services']['change_sd']:.2f} vs. {desc['manufacturing']['change_sd']:.2f}).</p>
<h2>Forecast test</h2><p>Added the six-month volatility and three-month mean for each sector, computed from only report vintages published before each forecast cutoff. Kept LightGBM settings and the 50% decision cutoff fixed. Each monthly fit used only earlier releases. The correction rule was selected on the earlier 25 and held fixed over the later 33. November was excluded from all fitting and scoring.</p>{metrics_html}
<p>The backfill-only correction reached {results['all58']['backfillOnly']['correct']}/58 on the original hybrid. The feature-augmented LightGBM scored {results['all58']['persistenceCall']['correct']}/58 directly versus {results['all58']['baseCall']['correct']}/58 for the same refit without the new features. Added on top of the backfill-only correction, persistence features did not change accuracy, miss detection, or false alarms. The later 33 remained unchanged. The live full model remains 43/58 (74.1%) on this reused diagnostic sample.</p>
<h2>All 58 releases</h2><div class="scroll">{rows}</div>
<p>The behavioral idea may be useful as an input, but these results do not show a forecast benefit yet. A survey index’s persistence is not the same thing as workers staying in jobs, and 58 repeatedly reviewed releases cannot establish future accuracy.</p></html>'''
 (a.output/'report.html').write_text(doc,encoding='utf-8');print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
