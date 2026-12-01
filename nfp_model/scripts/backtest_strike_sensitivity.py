"""Retrospective strike sensitivity: current BLS history is not a vintage archive."""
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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs', type=Path, required=True)
    p.add_argument('--metadata', type=Path, required=True)
    p.add_argument('--strikes', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if a.output.exists():
        raise FileExistsError('Choose a new output directory')
    metadata = json.loads(a.metadata.read_text(encoding='utf-8'))
    df = pd.read_csv(a.inputs).sort_values('target_month').reset_index(drop=True)
    strikes = pd.read_csv(a.strikes)
    if strikes.target_month.duplicated().any() or df.target_month.duplicated().any():
        raise ValueError('Duplicate months')
    df = df.merge(strikes[['target_month', 'large_strike_workers_thousands']], on='target_month', how='left', validate='one_to_one')
    # Shift by calendar month, not by the nearest available row. Missing remains missing.
    lookup = df.set_index('target_month').large_strike_workers_thousands.to_dict()
    df['strike_previous'] = [lookup.get(str(pd.Period(m, freq='M')-1), np.nan) for m in df.target_month]
    df['strike_change'] = df.large_strike_workers_thousands - df.strike_previous
    event_features = ['large_strike_workers_thousands', 'strike_previous', 'strike_change']
    rows = []
    for _, row in df[df.target_month >= '2018-01'].iterrows():
        start = str(pd.Period(row.target_month, freq='M')-120)
        train = df[(df.target_month >= start) & (df.target_month < row.target_month)
                   & (df.release_date < row.release_date) & df.target_actual.notna() & df.current_consensus.notna()]
        if len(train) < 60 or pd.isna(row.target_actual) or pd.isna(row.current_consensus):
            continue
        target = train.target_actual.astype(float)-train.current_consensus.astype(float)
        selected, _ = prune_correlated_features(train, metadata['original_candidates'], target)
        record = dict(target_month=row.target_month, release_date=row.release_date,
                      actual=float(row.target_actual), consensus=float(row.current_consensus),
                      strike_workers=row.large_strike_workers_thousands, strike_change=row.strike_change,
                      training_rows=len(train))
        for name, features in [('original', selected), ('strike_augmented', selected+event_features)]:
            model = make_lgb(CONFIG)
            model.fit(train[features].astype(float), target)
            record[name] = float(row.current_consensus + model.predict(row[features].astype(float).to_frame().T)[0])
            record[name+'_error'] = record[name]-record['actual']
        rows.append(record)
    frame = pd.DataFrame(rows)
    results = {}
    for name, subset in [('validation_2021_2023', frame[frame.target_month.between('2021-01','2023-12')]),
                         ('diagnostic_2024_onward', frame[frame.target_month >= '2024-01'])]:
        y, base, orig, event = (subset[k].to_numpy(float) for k in ('actual','consensus','original','strike_augmented'))
        results[name] = {'months': len(subset),
            'mae': {k: float(np.mean(abs(subset[k]-y))) for k in ('consensus','original','strike_augmented')},
            'augmented_vs_original_mae_improvement': float(np.mean(abs(orig-y)-abs(event-y))),
            'augmented_vs_original_95_block_bootstrap': paired_block_interval(y,event,orig),
            'augmented_vs_consensus_mae_improvement': float(np.mean(abs(base-y)-abs(event-y))),
            'augmented_vs_consensus_95_block_bootstrap': paired_block_interval(y,event,base),
            'strike_months_nonzero': int((subset.strike_workers > 0).sum())}
    a.output.mkdir(parents=True)
    frame.to_csv(a.output/'monthly_strike_sensitivity.csv', index=False)
    result = dict(results=results, inputs_sha256=hash_file(a.inputs), strikes_sha256=hash_file(a.strikes),
                  features=event_features, status='retrospective_sensitivity_not_point_in_time',
                  limitations=['BLS current history may reflect later revisions; preliminary cutoff vintages are unverified.',
                    'Zero means no large strike listed, not proof of no strikes.',
                    'Historical inputs and consensus are not fully certified.',
                    'Previously inspected periods; no causal claim or live promotion.',
                    'No weather feature: a complete cutoff-eligible historical weather dataset was not established.'])
    (a.output/'summary.json').write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
