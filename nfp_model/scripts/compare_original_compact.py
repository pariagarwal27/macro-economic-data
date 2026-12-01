"""Compare original pruned LightGBM, compact LightGBM and consensus on common rows."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pit_research import FEATURES, CONFIG, interval_from_prior
from rolling_origin_lgb_experiment import paired_block_interval
from train_lightgbm_failure_fixes import prune_correlated_features
from train_nfp_ridge import hash_file
from train_surprise_midas_ensemble import make_lgb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output directory')
    metadata = json.loads(args.metadata.read_text(encoding='utf-8'))
    data = pd.read_csv(args.inputs).sort_values('target_month').reset_index(drop=True)
    if data.target_month.duplicated().any():
        raise ValueError('Duplicate target month')
    candidates = metadata['original_candidates']
    if any(name not in data for name in candidates):
        raise ValueError('Input does not contain the original candidate set')
    core = [name for name in FEATURES if name in data]
    rows = []
    for _, origin in data[data.target_month >= '2018-01'].iterrows():
        beginning = str(pd.Period(origin.target_month, freq='M') - 120)
        train = data[(data.target_month >= beginning) & (data.target_month < origin.target_month)
                     & (data.release_date < origin.release_date)
                     & data.target_actual.notna() & data.current_consensus.notna()]
        if len(train) < 60 or pd.isna(origin.target_actual) or pd.isna(origin.current_consensus):
            continue
        target = train.target_actual.astype(float) - train.current_consensus.astype(float)
        selected, _ = prune_correlated_features(train, candidates, target)
        predictions = {'consensus': float(origin.current_consensus)}
        for name, features in [('original_lightgbm', selected), ('compact_lightgbm', core)]:
            model = make_lgb(CONFIG)
            model.fit(train[features].astype(float), target)
            predictions[name] = float(origin.current_consensus + model.predict(origin[features].astype(float).to_frame().T)[0])
        row = {'target_month': origin.target_month, 'release_date': origin.release_date,
               'actual': float(origin.target_actual), 'training_rows': len(train),
               'original_feature_count': len(selected)}
        for name, value in predictions.items():
            previous = [r[name + '_error'] for r in rows if r['release_date'] < origin.release_date][-60:]
            interval = interval_from_prior(value, previous)
            row[name] = value
            row[name + '_error'] = value - row['actual']
            row[name + '_absolute_error'] = abs(row[name + '_error'])
            row[name + '_lower_80'] = interval['lower'] if interval else None
            row[name + '_upper_80'] = interval['upper'] if interval else None
        rows.append(row)
    frame = pd.DataFrame(rows)
    reports = {}
    for period, subset in [('validation_2021_2023', frame[frame.target_month.between('2021-01', '2023-12')]),
                           ('diagnostic_2024_onward', frame[frame.target_month >= '2024-01'])]:
        reports[period] = {}
        for name in ['consensus', 'original_lightgbm', 'compact_lightgbm']:
            if subset.empty:
                continue
            actual = subset.actual.to_numpy(float)
            forecast = subset[name].to_numpy(float)
            baseline = subset.consensus.to_numpy(float)
            valid = subset.dropna(subset=[name + '_lower_80', name + '_upper_80'])
            reports[period][name] = {'months': len(subset), 'mae': float(np.mean(abs(forecast-actual))),
                'rmse': float(np.sqrt(np.mean((forecast-actual)**2))), 'bias': float(np.mean(forecast-actual)),
                'mae_improvement_vs_consensus': float(np.mean(abs(actual-baseline)-abs(actual-forecast))),
                'paired_bootstrap_95': paired_block_interval(actual, forecast, baseline),
                'interval_months': len(valid),
                'interval_coverage': float(((valid.actual >= valid[name+'_lower_80']) & (valid.actual <= valid[name+'_upper_80'])).mean()) if len(valid) else None,
                'interval_mean_width': float((valid[name+'_upper_80']-valid[name+'_lower_80']).mean()) if len(valid) else None}
        if not subset.empty:
            reports[period]['original_vs_compact_mae_improvement'] = float(np.mean(subset.compact_lightgbm_absolute_error - subset.original_lightgbm_absolute_error))
            reports[period]['original_vs_compact_paired_bootstrap_95'] = paired_block_interval(subset.actual.to_numpy(float), subset.original_lightgbm.to_numpy(float), subset.compact_lightgbm.to_numpy(float))
    args.output.mkdir(parents=True)
    frame.to_csv(args.output / 'monthly_forecasts.csv', index=False)
    summary = {'input_sha256': hash_file(args.inputs), 'metadata_sha256': hash_file(args.metadata),
               'config': CONFIG, 'compact_features': core, 'candidate_count': len(candidates),
               'results': reports, 'limitations': metadata['limitations'] + [
                   'Reconstructed rolling forecasts and prior-error intervals are conditional on historical inputs.',
                   'Bootstrap intervals are descriptive; no model is promoted.']}
    (args.output / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
