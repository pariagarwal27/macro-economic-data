"""Compare recency-weighted original LightGBM with consensus chronologically."""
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

HALF_LIVES = (12, 24, 36, 60, 120)


def recency_weights(target_months, origin_month, half_life):
    """Age in calendar months; mean-normalized to preserve regularization scale."""
    if half_life <= 0:
        raise ValueError('Half-life must be positive')
    origin = pd.Period(origin_month, freq='M').ordinal
    ages = np.array([origin - pd.Period(value, freq='M').ordinal for value in target_months], dtype=float)
    if not len(ages) or np.any(ages <= 0):
        raise ValueError('Training targets must precede the forecast month')
    weights = np.exp2(-(ages-1) / half_life)
    return weights / weights.mean()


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
    rows = []
    for _, origin in data[data.target_month >= '2018-01'].iterrows():
        start = str(pd.Period(origin.target_month, freq='M')-120)
        training = data[(data.target_month >= start) & (data.target_month < origin.target_month)
                        & (data.release_date < origin.release_date) & data.target_actual.notna()
                        & data.current_consensus.notna()]
        if len(training) < 60 or pd.isna(origin.target_actual) or pd.isna(origin.current_consensus):
            continue
        target = training.target_actual.astype(float)-training.current_consensus.astype(float)
        features, _ = prune_correlated_features(training, metadata['original_candidates'], target)
        row = dict(target_month=origin.target_month, release_date=origin.release_date,
                   actual=float(origin.target_actual), consensus=float(origin.current_consensus),
                   training_rows=len(training), feature_count=len(features))
        for half_life in [None, *HALF_LIVES]:
            name = 'original' if half_life is None else f'half_life_{half_life}'
            model = make_lgb(CONFIG)
            kwargs = {} if half_life is None else {'model__sample_weight': recency_weights(training.target_month, origin.target_month, half_life)}
            model.fit(training[features].astype(float), target, **kwargs)
            row[name] = float(origin.current_consensus + model.predict(origin[features].astype(float).to_frame().T)[0])
            row[name+'_error'] = row[name] - row['actual']
        rows.append(row)
    frame = pd.DataFrame(rows)
    names = ['original'] + [f'half_life_{x}' for x in HALF_LIVES]
    validation = frame[frame.target_month.between('2021-01','2023-12')]
    selected = min(names, key=lambda name: (float((validation[name]-validation.actual).abs().mean()), names.index(name)))
    results = {}
    for period, part in [('validation_2021_2023', validation),
                         ('diagnostic_2024_2026', frame[frame.target_month.between('2024-01','2026-09')])]:
        y, consensus, original = (part[k].to_numpy(float) for k in ['actual','consensus','original'])
        results[period] = {'consensus_mae':float(np.mean(abs(y-consensus))), 'models':{}}
        for name in names:
            f = part[name].to_numpy(float)
            gain = abs(y-consensus)-abs(y-f)
            results[period]['models'][name] = dict(months=len(part), mae=float(np.mean(abs(y-f))),
                rmse=float(np.sqrt(np.mean((y-f)**2)),), bias=float(np.mean(f-y)),
                improvement_vs_consensus=float(np.mean(gain)),
                improvement_vs_consensus_95=paired_block_interval(y,f,consensus),
                improvement_vs_original=float(np.mean(abs(y-original)-abs(y-f))),
                improvement_vs_original_95=paired_block_interval(y,f,original),
                months_beating_consensus=int((gain>1e-9).sum()))
    args.output.mkdir(parents=True)
    frame.to_csv(args.output/'monthly_forecasts.csv', index=False)
    report = {'input_sha256':hash_file(args.inputs), 'metadata_sha256':hash_file(args.metadata),
        'half_life_months':list(HALF_LIVES), 'validation_selected':selected, 'results':results,
        'weighting':'2^(-(age_months-1)/half_life), normalized to mean 1 per fit; only LightGBM sample weights change. Feature pruning, imputation and scaling remain unweighted.',
        'limitations':['Historical input vintages and consensus cutoff are not fully certified.',
          'The selected original configuration and the 2024–2026 period were previously inspected; no untouched holdout.',
          'Bootstrap intervals are descriptive and do not adjust for searching multiple half-lives.',
          'No production model or forecast gate is changed.']}
    (args.output/'summary.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
