"""Retrospective lagged BLS weather absence sensitivity; never use target-month CPS."""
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


def attach_lagged_weather(data, weather):
    if data.target_month.duplicated().any() or weather.reference_month.duplicated().any():
        raise ValueError('Duplicate target or reference months')
    weather = weather.set_index('reference_month')
    releases = data.set_index('target_month').release_date.to_dict()
    features = ['weather_short_hours_lag1', 'weather_absent_lag1']
    values = []
    for row in data.itertuples():
        previous = str(pd.Period(row.target_month, freq='M')-1)
        release = releases.get(previous)
        if previous not in weather.index or not release or pd.Timestamp(release) >= pd.Timestamp(row.release_date):
            values.append([np.nan, np.nan])
        else:
            values.append([weather.at[previous, 'weather_short_hours_thousands'],
                           weather.at[previous, 'weather_absent_thousands']])
    result = data.copy()
    result[features] = pd.DataFrame(values, index=data.index, columns=features)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--weather', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output directory')
    metadata = json.loads(args.metadata.read_text(encoding='utf-8'))
    data = pd.read_csv(args.inputs).sort_values('target_month').reset_index(drop=True)
    weather = pd.read_csv(args.weather)
    data = attach_lagged_weather(data, weather)
    features = ['weather_short_hours_lag1', 'weather_absent_lag1']
    rows = []
    for _, origin in data[data.target_month.between('2006-01', '2016-12')].iterrows():
        start = str(pd.Period(origin.target_month, freq='M')-120)
        training = data[(data.target_month >= start) & (data.target_month < origin.target_month)
                        & (data.release_date < origin.release_date) & data.target_actual.notna()
                        & data.current_consensus.notna()]
        if len(training) < 60 or pd.isna(origin.target_actual) or pd.isna(origin.current_consensus):
            continue
        target = training.target_actual.astype(float)-training.current_consensus.astype(float)
        selected, _ = prune_correlated_features(training, metadata['original_candidates'], target)
        record = {'target_month': origin.target_month, 'release_date': origin.release_date,
                  'actual': float(origin.target_actual), 'consensus': float(origin.current_consensus),
                  'training_rows': len(training), **{f: origin[f] for f in features}}
        for name, cols in [('original', selected), ('weather_augmented', selected+features)]:
            model = make_lgb(CONFIG)
            model.fit(training[cols].astype(float), target)
            record[name] = float(origin.current_consensus + model.predict(origin[cols].astype(float).to_frame().T)[0])
            record[name+'_error'] = record[name]-record['actual']
        rows.append(record)
    frame = pd.DataFrame(rows)
    results = {}
    for label, subset in [('2011_2013', frame[frame.target_month.between('2011-01','2013-12')]),
                          ('2014_2016', frame[frame.target_month.between('2014-01','2016-12')])]:
        y, baseline, orig, augmented = (subset[k].to_numpy(float) for k in ['actual','consensus','original','weather_augmented'])
        if not len(y):
            continue
        results[label] = {'months': len(y), 'weather_present': int(subset.weather_absent_lag1.notna().sum()),
            'mae': {name: float(np.mean(abs(subset[name]-y))) for name in ['consensus','original','weather_augmented']},
            'rmse': {name: float(np.sqrt(np.mean((subset[name]-y)**2))) for name in ['consensus','original','weather_augmented']},
            'weather_vs_original_mae_improvement': float(np.mean(abs(y-orig)-abs(y-augmented))),
            'weather_vs_original_bootstrap_95': paired_block_interval(y, augmented, orig),
            'weather_vs_consensus_mae_improvement': float(np.mean(abs(y-baseline)-abs(y-augmented))),
            'weather_vs_consensus_bootstrap_95': paired_block_interval(y, augmented, baseline)}
    args.output.mkdir(parents=True)
    frame.to_csv(args.output/'monthly_forecasts.csv', index=False)
    summary = {'results': results, 'inputs_sha256': hash_file(args.inputs), 'weather_sha256': hash_file(args.weather),
               'features': features, 'status': 'retrospective_conditional_sensitivity',
               'limitations': ['Weather data come from a 2017 historical BLS table; original vintages are not independently certified.',
                 'CPS weather values are only used after the preceding NFP release; same-month values are excluded.',
                 'CPS reference week differs from establishment-specific CES pay periods and weather absences are not payroll losses.',
                 'History ends in 2016; 2024–2026 event months cannot be evaluated.',
                 'Consensus and other historical inputs are not fully certified; intervals are descriptive.',
                 'No model is promoted.']}
    (args.output/'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
