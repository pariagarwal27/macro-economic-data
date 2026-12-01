"""Evaluate blends of saved original walk-forward forecasts and consensus.

Fixed weights are research comparisons. The 2024+ period is already inspected.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pit_research import interval_from_prior
from rolling_origin_lgb_experiment import paired_block_interval
from train_nfp_ridge import hash_file

WEIGHTS = (0., .25, .5, .75, 1.)


def evaluate(frame):
    frame = frame.sort_values(['release_date', 'target_month']).reset_index(drop=True).copy()
    if frame.target_month.duplicated().any():
        raise ValueError('Duplicate target month')
    for field in ('actual', 'consensus', 'original_lightgbm'):
        if not np.isfinite(pd.to_numeric(frame[field], errors='coerce')).all():
            raise ValueError('Missing or nonfinite ' + field)
    frame['release_date'] = pd.to_datetime(frame.release_date, errors='raise')
    adjustment = frame.original_lightgbm - frame.consensus
    for w in WEIGHTS:
        frame[f'weight_{w:g}'] = frame.consensus + w * adjustment
    weights, counts = [], []
    for i, row in frame.iterrows():
        past = frame.iloc[:i]
        past = past[past.release_date < row.release_date].tail(24)
        counts.append(len(past))
        if len(past) < 12:
            weights.append(0.)
        else:
            weights.append(min(WEIGHTS, key=lambda w: (float((past[f'weight_{w:g}'] - past.actual).abs().mean()), w)))
    frame['adaptive_weight'] = weights
    frame['adaptive_prior_months'] = counts
    frame['adaptive'] = frame.consensus + frame.adaptive_weight * adjustment
    names = [f'weight_{w:g}' for w in WEIGHTS] + ['adaptive']
    for name in names:
        frame[name + '_error'] = frame[name] - frame.actual
        lowers, uppers = [], []
        for i, row in frame.iterrows():
            past = frame.iloc[:i]
            past = past[past.release_date < row.release_date].tail(60)
            interval = interval_from_prior(float(row[name]), past[name + '_error'].to_numpy(float))
            lowers.append(interval['lower'] if interval else np.nan)
            uppers.append(interval['upper'] if interval else np.nan)
        frame[name + '_lower_80'], frame[name + '_upper_80'] = lowers, uppers
    validation = frame[frame.target_month.between('2021-01', '2023-12')]
    if validation.empty:
        raise ValueError('No validation observations')
    selected = min(WEIGHTS, key=lambda w: (float((validation[f'weight_{w:g}']-validation.actual).abs().mean()), w))
    reports = {}
    for period, subset in [('validation_2021_2023', validation),
                           ('diagnostic_2024_onward', frame[frame.target_month >= '2024-01'])]:
        reports[period] = {}
        if subset.empty:
            continue
        actual, consensus = subset.actual.to_numpy(float), subset.consensus.to_numpy(float)
        for name in names:
            forecast = subset[name].to_numpy(float)
            error = forecast-actual
            gain = abs(consensus-actual)-abs(error)
            with_interval = subset.dropna(subset=[name+'_lower_80', name+'_upper_80'])
            reports[period][name] = dict(months=len(subset), mae=float(np.mean(abs(error))),
                rmse=float(np.sqrt(np.mean(error**2))), bias=float(np.mean(error)),
                mae_improvement_vs_consensus=float(np.mean(gain)),
                paired_bootstrap_95=paired_block_interval(actual, forecast, consensus),
                months_better=int((gain > 1e-9).sum()), months_tied=int((abs(gain) <= 1e-9).sum()),
                interval_months=len(with_interval),
                interval_coverage=float(((with_interval.actual >= with_interval[name+'_lower_80']) & (with_interval.actual <= with_interval[name+'_upper_80'])).mean()) if len(with_interval) else None,
                interval_mean_width=float((with_interval[name+'_upper_80']-with_interval[name+'_lower_80']).mean()) if len(with_interval) else None)
        reports[period]['adaptive_weight_counts'] = {str(k): int(v) for k,v in subset.adaptive_weight.value_counts().sort_index().items()}
    return frame, {'validation_selected_weight': selected, 'results': reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output directory')
    frame, summary = evaluate(pd.read_csv(args.input))
    summary.update(source_sha256=hash_file(args.input), weights=list(WEIGHTS),
                   method='Rolling selection uses up to 24 earlier released forecast errors, requires 12; ties favor consensus. Validation-selected fixed weight uses all 2021–2023 errors.',
                   limitations=['Historical feature vintages and consensus cutoff are not fully certified.',
                                '2024 onward was previously inspected; it is diagnostic, not an untouched holdout.',
                                'Confidence intervals are paired circular three-month block bootstrap intervals.',
                                'Empirical forecast intervals use up to 60 earlier errors and do not guarantee coverage.',
                                'No model is promoted.'])
    args.output.mkdir(parents=True)
    frame.to_csv(args.output / 'monthly_blends.csv', index=False)
    (args.output / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
