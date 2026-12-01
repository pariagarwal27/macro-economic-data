"""Run compact-model comparisons on conditional reconstructed observations."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pit_research import FEATURES, CONFIG, interval_from_prior
from train_nfp_ridge import make_pipeline, hash_file
from train_surprise_midas_ensemble import make_lgb
from rolling_origin_lgb_experiment import paired_block_interval


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output directory')
    df = pd.read_csv(args.inputs).sort_values('target_month').reset_index(drop=True)
    if df.target_month.duplicated().any():
        raise ValueError('Duplicate target months')
    features = [f for f in FEATURES if f in df]
    rows = []
    for _, origin in df.iterrows():
        train = df[(df.target_month < origin.target_month) & (df.release_date < origin.release_date)
                   & df.target_actual.notna() & df.current_consensus.notna()].tail(120)
        if len(train) < 60 or pd.isna(origin.current_consensus) or pd.isna(origin.target_actual):
            continue
        y = train.target_actual - train.current_consensus
        forecasts = {'consensus': float(origin.current_consensus)}
        for name, model in [('compact_lightgbm', make_lgb(CONFIG)), ('compact_ridge', make_pipeline(1000.))]:
            model.fit(train[features].astype(float), y.astype(float))
            forecasts[name] = float(origin.current_consensus + model.predict(origin[features].astype(float).to_frame().T)[0])
        for name, forecast in forecasts.items():
            previous_errors = [r['error'] for r in rows if r['model'] == name and r['release_date'] < origin.release_date][-60:]
            interval = interval_from_prior(forecast, previous_errors)
            rows.append(dict(target_month=origin.target_month, release_date=origin.release_date, model=name,
                             actual=float(origin.target_actual), consensus=float(origin.current_consensus), forecast=forecast,
                             error=forecast-float(origin.target_actual), training_rows=len(train),
                             lower=interval['lower'] if interval else None, upper=interval['upper'] if interval else None))
    frame = pd.DataFrame(rows)
    reports = {}
    for label, subset in [('validation_2021_2023', frame[frame.target_month.between('2021-01', '2023-12')]),
                          ('diagnostic_2024_onward', frame[frame.target_month >= '2024-01'])]:
        reports[label] = {}
        for name, group in subset.groupby('model'):
            actual = group.actual.to_numpy(float)
            forecast = group.forecast.to_numpy(float)
            consensus = group.consensus.to_numpy(float)
            errors = forecast-actual
            available = group.dropna(subset=['lower', 'upper'])
            reports[label][name] = dict(months=len(group), mae=float(np.mean(abs(errors))),
                rmse=float(np.sqrt(np.mean(errors**2))), bias=float(np.mean(errors)),
                paired_mae_improvement=float(np.mean(abs(actual-consensus)-abs(errors))),
                improvement_interval_95=paired_block_interval(actual, forecast, consensus),
                interval_months=len(available),
                interval_coverage=float(((available.actual >= available.lower) & (available.actual <= available.upper)).mean()) if len(available) else None,
                interval_mean_width=float((available.upper-available.lower).mean()) if len(available) else None)
    args.output.mkdir(parents=True)
    frame.to_csv(args.output / 'forecasts.csv', index=False)
    summary = {'source_sha256': hash_file(args.inputs), 'features': features, 'results': reports,
               'limitations': ['Conditional historical inputs; source vintages and consensus cutoff are not fully verified.',
                               '2024 onward has been inspected previously; it is diagnostic.',
                               'Intervals use earlier reconstructed forecast errors and do not guarantee coverage.',
                               'No candidate is promoted.']}
    (args.output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
