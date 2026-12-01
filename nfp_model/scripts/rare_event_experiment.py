"""Retrospective, chronological rare-event LightGBM comparison; no promotion."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd

from backtest_noaa_survey_weather import merge_inputs
from pit_research import CONFIG
from rolling_origin_lgb_experiment import paired_block_interval
from train_lightgbm_failure_fixes import prune_correlated_features
from train_nfp_ridge import hash_file
from train_surprise_midas_ensemble import make_lgb

EVENTS = ['large_strike_workers_thousands', 'strike_change', 'near_coast_hurricane_count']
SPEC = [('original', 20, False), ('small_leaf_10', 10, False), ('small_leaf_5', 5, False),
        ('events_leaf_20', 20, True), ('events_leaf_10', 10, True), ('events_leaf_5', 5, True)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('inputs', 'metadata', 'weather', 'strikes', 'output'):
        parser.add_argument('--'+key, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): raise FileExistsError('Choose a new output directory')
    metadata = json.loads(args.metadata.read_text(encoding='utf-8'))
    data = merge_inputs(pd.read_csv(args.inputs), pd.read_csv(args.weather))
    strikes = pd.read_csv(args.strikes)
    if strikes.target_month.duplicated().any(): raise ValueError('Duplicate strike month')
    data = data.merge(strikes[['target_month','large_strike_workers_thousands']], on='target_month', how='left', validate='one_to_one').sort_values('target_month')
    lookup = data.set_index('target_month').large_strike_workers_thousands.to_dict()
    data['strike_change'] = [v-lookup.get(str(pd.Period(m,freq='M')-1),np.nan) for m,v in zip(data.target_month,data.large_strike_workers_thousands)]
    rows = []
    for _, origin in data[data.target_month.between('2017-01','2025-12')].iterrows():
        start = str(pd.Period(origin.target_month,freq='M')-120)
        train = data[(data.target_month>=start)&(data.target_month<origin.target_month)&(data.release_date<origin.release_date)
                     &data.target_actual.notna()&data.current_consensus.notna()]
        if len(train)<60 or pd.isna(origin.target_actual) or pd.isna(origin.current_consensus): continue
        target=train.target_actual.astype(float)-train.current_consensus.astype(float)
        selected,_=prune_correlated_features(train,metadata['original_candidates'],target)
        record={'target_month':origin.target_month,'release_date':origin.release_date,'actual':float(origin.target_actual),
                'consensus':float(origin.current_consensus), 'training_rows':len(train),
                **{f:origin[f] for f in EVENTS}}
        for name, leaf, event in SPEC:
            features=selected+(EVENTS if event else [])
            config={**CONFIG,'min_child_samples':leaf}
            model=make_lgb(config)
            model.fit(train[features].astype(float),target)
            record[name]=float(origin.current_consensus+model.predict(origin[features].astype(float).to_frame().T)[0])
            if event:
                imp=model.named_steps['model'].feature_importances_
                record[name+'_event_splits']=int(sum(imp[len(selected):len(features)]) + sum(imp[len(features)+len(selected):len(features)*2]))
                for offset, feature in enumerate(EVENTS):
                    idx=len(selected)+offset
                    record[name+'_'+feature+'_splits']=int(imp[idx]+imp[len(features)+idx])
        rows.append(record)
    frame=pd.DataFrame(rows)
    validation=frame[frame.target_month.between('2021-01','2023-12')]
    selected=min((name for name,_,_ in SPEC),key=lambda name:(float((validation[name]-validation.actual).abs().mean()),[x[0] for x in SPEC].index(name)))
    reports={}
    for label, start, end in [('validation_2021_2023','2021-01','2023-12'),('diagnostic_2024_2025','2024-01','2025-12')]:
        subset=frame[frame.target_month.between(start,end)]
        actual,consensus,original=(subset[k].to_numpy(float) for k in ['actual','consensus','original'])
        reports[label]={}
        for name,_,event in SPEC:
            forecast=subset[name].to_numpy(float)
            gains=abs(actual-consensus)-abs(actual-forecast)
            reports[label][name]={'months':len(subset),'mae':float(np.mean(abs(actual-forecast))),
                'rmse':float(np.sqrt(np.mean((actual-forecast)**2))),'bias':float(np.mean(forecast-actual)),
                'improvement_vs_consensus':float(np.mean(gains)),
                'improvement_vs_consensus_95':paired_block_interval(actual,forecast,consensus),
                'improvement_vs_original':float(np.mean(abs(actual-original)-abs(actual-forecast))),
                'improvement_vs_original_95':paired_block_interval(actual,forecast,original),
                'months_beating_consensus':int((gains>1e-9).sum()),
                'event_splits_total':int(subset[name+'_event_splits'].sum()) if event else None,
                'splits_by_event':{feature:int(subset[name+'_'+feature+'_splits'].sum()) for feature in EVENTS} if event else None}
    args.output.mkdir(parents=True)
    frame.to_csv(args.output/'monthly_forecasts.csv',index=False)
    result={'validation_selected':selected,'results':reports,'input_sha256':hash_file(args.inputs),
        'weather_sha256':hash_file(args.weather),'strike_sha256':hash_file(args.strikes),
        'event_features':EVENTS,'status':'conditional_retrospective_research',
        'limitations':['Event history and historical model inputs are retrospective and not verified at each cutoff.',
                       'The model settings and 2024–2025 period have already been inspected; no untouched holdout.',
                       'Hurricane archive ends in 2025; 2026 is excluded rather than treated as no hurricane.',
                       'Hurricane proximity and large-strike counts are imperfect event proxies.',
                       'Model selection and confidence intervals are exploratory; no model is promoted.']}
    (args.output/'summary.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__': main()
