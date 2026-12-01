"""Conditional NOAA survey-week sensitivity, with an explicit 2026 archive gap."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pit_research import CONFIG
from rolling_origin_lgb_experiment import paired_block_interval
from train_lightgbm_failure_fixes import prune_correlated_features
from train_nfp_ridge import hash_file
from train_surprise_midas_ensemble import make_lgb

STATION = ['snow_mm', 'precip_mm', 'cold_days']
HURRICANE = ['near_coast_hurricane_count', 'near_coast_hurricane_max_wind_knots']


def merge_inputs(data, weather):
    if data.target_month.duplicated().any() or weather.target_month.duplicated().any():
        raise ValueError('Duplicate target months')
    data=data.merge(weather,on='target_month',how='left',validate='one_to_one')
    # End of reference week must precede the prior-day cutoff, not merely release day.
    release=pd.to_datetime(data.release_date,errors='raise')
    end=pd.to_datetime(data.week_end,errors='coerce')
    invalid=end.isna() | (end >= release - pd.Timedelta(days=1))
    data.loc[invalid, STATION+HURRICANE] = np.nan
    return data


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs',type=Path,required=True)
    p.add_argument('--metadata',type=Path,required=True)
    p.add_argument('--weather',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError('Choose a new output directory')
    meta=json.loads(a.metadata.read_text(encoding='utf-8'))
    df=merge_inputs(pd.read_csv(a.inputs),pd.read_csv(a.weather)).sort_values('target_month')
    rows=[]
    for _, origin in df[df.target_month.between('2017-01','2026-09')].iterrows():
        start=str(pd.Period(origin.target_month,freq='M')-120)
        training=df[(df.target_month>=start)&(df.target_month<origin.target_month)
                    &(df.release_date<origin.release_date)&df.target_actual.notna()&df.current_consensus.notna()]
        if len(training)<60 or pd.isna(origin.current_consensus) or pd.isna(origin.target_actual): continue
        target=training.target_actual.astype(float)-training.current_consensus.astype(float)
        selected,_=prune_correlated_features(training,meta['original_candidates'],target)
        row=dict(target_month=origin.target_month,release_date=origin.release_date,actual=float(origin.target_actual),
                 consensus=float(origin.current_consensus),training_rows=len(training),
                 **{name:origin[name] for name in STATION+HURRICANE})
        specifications=[('original',selected),('stations',selected+STATION)]
        if origin.target_month < '2026-01' and pd.notna(origin.near_coast_hurricane_count):
            specifications.append(('stations_hurricane',selected+STATION+HURRICANE))
        for name,features in specifications:
            model=make_lgb(CONFIG)
            model.fit(training[features].astype(float),target)
            row[name]=float(origin.current_consensus+model.predict(origin[features].astype(float).to_frame().T)[0])
            row[name+'_error']=row[name]-row['actual']
        rows.append(row)
    frame=pd.DataFrame(rows)
    reports={}
    for label,lo,hi in [('2017_2019','2017-01','2019-12'),('2020_2023','2020-01','2023-12'),
                         ('2024_2025','2024-01','2025-12'),('2026_station_only','2026-01','2026-09')]:
        subset=frame[frame.target_month.between(lo,hi)]
        reports[label]={}
        for name in ['original','stations','stations_hurricane']:
            part=subset.dropna(subset=[name])
            if part.empty: continue
            y,c,o,f=(part[k].to_numpy(float) for k in ['actual','consensus','original',name])
            reports[label][name]={'months':len(part),'consensus_mae':float(np.mean(abs(y-c))),
                'original_mae':float(np.mean(abs(y-o))),'mae':float(np.mean(abs(y-f))),
                'rmse':float(np.sqrt(np.mean((y-f)**2))), 'bias':float(np.mean(f-y)),
                'improvement_vs_consensus':float(np.mean(abs(y-c)-abs(y-f))),
                'improvement_vs_consensus_95':paired_block_interval(y,f,c),
                'improvement_vs_original':float(np.mean(abs(y-o)-abs(y-f))),
                'improvement_vs_original_95':paired_block_interval(y,f,o)}
    a.output.mkdir(parents=True)
    frame.to_csv(a.output/'monthly_forecasts.csv',index=False)
    summary={'results':reports,'input_sha256':hash_file(a.inputs),'weather_sha256':hash_file(a.weather),
      'status':'retrospective_conditional_not_verified_point_in_time',
      'limitations':['NOAA daily station data and HURDAT2 are retrospectively revised and their historical cutoff vintages are not verified.',
        'Ten stations are an unweighted convenience sample, not nationally representative; the CPS-like week is a proxy for diverse CES pay periods.',
        'Hurricane proximity is within 250 km of selected coastal cities; it is not a national landfall or damage measure.',
        'HURDAT2 archive ends in 2025; 2026 station-only model cannot measure hurricanes.',
        'Forecast settings and inspected periods were selected in prior work; no untouched holdout.',
        'Consensus and historical model inputs remain conditional.']}
    (a.output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__': main()
