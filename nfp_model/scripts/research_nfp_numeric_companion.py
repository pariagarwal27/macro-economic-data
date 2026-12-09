"""Experimental numeric companion to the frozen NFP direction model.

Uses the same 56 feature slots and fixed tree settings, chronological refits,
and a regression-L1 target of actual minus consensus in thousands of jobs.
This script does not promote a model or modify the dashboard.
"""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from rebuild_nfp_direction import training_rows

ROOT = Path(__file__).resolve().parents[1]


def metrics(frame, column):
    error = frame[column] - frame.actual
    return dict(n=len(frame), mae_k=float(error.abs().mean()),
                rmse_k=float(np.sqrt((error ** 2).mean())), bias_k=float(error.mean()),
                direction_accuracy_pct=float(100 * ((frame[column] > frame.consensus) ==
                                                      (frame.actual > frame.consensus)).mean()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    input_path = ROOT / 'results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv'
    digest = hashlib.sha256(input_path.read_bytes()).hexdigest()
    data = pd.read_csv(input_path)
    bundle = joblib.load(ROOT / 'results/unified_main_nfp/model.joblib')
    features = bundle['features']
    assert len(features) == 56
    params = bundle['model'].get_params().copy()
    params['objective'] = 'regression_l1'
    params.pop('class_weight', None)
    saved = pd.read_csv(ROOT / 'results/later_adp_breadth_correction.csv')
    rows = []
    # Begin before the scored window to collect prior out-of-sample errors.
    for _, origin in data[data.target_month >= '2017-01'].iterrows():
        train = training_rows(data, origin)
        if len(train) < 60 or pd.isna(origin.current_consensus) or pd.isna(origin.target_actual):
            continue
        assert (train.target_month < origin.target_month).all()
        assert (train.release_date < origin.release_date).all()
        model = LGBMRegressor(**params)
        model.fit(train[features].astype(float), train.target_actual - train.current_consensus)
        surprise = float(model.predict(origin[features].to_frame().T.astype(float))[0])
        estimate = float(origin.current_consensus + surprise)
        prior = [r for r in rows if r['release_date'] < origin.release_date]
        radius = (float(np.quantile([abs(r['estimate'] - r['actual']) for r in prior[-60:]], .8,
                                   method='higher')) if len(prior) >= 12 else None)
        rows.append(dict(month=origin.target_month, release_date=origin.release_date,
                         actual=float(origin.target_actual), consensus=float(origin.current_consensus),
                         estimate=estimate, surprise=surprise, training_n=len(train),
                         latest_training_release=train.release_date.max(),
                         lower80=estimate-radius if radius is not None else None,
                         upper80=estimate+radius if radius is not None else None))
    all_predictions = pd.DataFrame(rows)
    scored = all_predictions.merge(saved[['month', 'fixed']], on='month', validate='one_to_one')
    assert len(scored) == 58
    scored['numeric_direction'] = np.where(scored.estimate > scored.consensus, 'Beat', 'Miss')
    scored['agrees_with_hybrid'] = scored.numeric_direction == scored.fixed
    results = {}
    for split, part in [('all58', scored), ('later33', scored[scored.month >= '2024-01'])]:
        results[split] = dict(numeric=metrics(part, 'estimate'), consensus=metrics(part, 'consensus'),
                             agreement_with_hybrid=int(part.agrees_with_hybrid.sum()),
                             hybrid_correct=int(((part.fixed == 'Beat') == (part.actual > part.consensus)).sum()),
                             interval_coverage_pct=float(100 * ((part.actual >= part.lower80) &
                                                                (part.actual <= part.upper80)).mean()),
                             mean_interval_width_k=float((part.upper80 - part.lower80).mean()))
    final = data[data.target_actual.notna() & data.current_consensus.notna()].tail(120)
    final_model = LGBMRegressor(**params)
    final_model.fit(final[features].astype(float), final.target_actual-final.current_consensus)
    joblib.dump(dict(model=final_model, features=features, status='experimental_numeric_companion',
                     training_end=final.release_date.max()), args.output/'model.joblib')
    # Read only the selected live direction snapshot; never persist this estimate as a real release.
    database = ROOT.parent / 'data/macro-with-release-history.db'
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("select * from nfp_direction_runs where model_id='nfp_adp_breadth_hybrid_43_of_58' order by id desc limit 1").fetchone()
    live = None
    if row:
        payload = json.loads(row['inputs_json'])
        x = pd.DataFrame([{f: payload['features'].get(f) for f in features}], columns=features).astype(float)
        consensus = float(row['consensus_value'])
        estimate = consensus + float(final_model.predict(x)[0])
        radius = float(np.quantile((all_predictions.estimate-all_predictions.actual).abs().tail(60), .8, method='higher'))
        live = dict(target_month=row['target_month'], release_at=row['release_at'],
                    inputs_as_of=row['created_at'], generated_at=pd.Timestamp.now(tz='UTC').isoformat(),
                    direction_model=row['model_id'], direction_call=row['direction_call'],
                    consensus_k=consensus, estimate_k=estimate, estimate_jobs=round(estimate*1000),
                    numeric_implied_direction='beat' if estimate > consensus else 'miss',
                    agrees_with_direction=(estimate > consensus) == (row['direction_call'] == 'beat'),
                    lower80_jobs=round((estimate-radius)*1000), upper80_jobs=round((estimate+radius)*1000),
                    available_inputs=int(x.notna().sum(axis=1).iloc[0]), total_inputs=56,
                    status='provisional_experimental', note='Claims/Services may still await today’s release. No forced agreement with classifier.')
    summary = dict(method='Same 56 feature slots and saved tree hyperparameters; objective changed to regression_l1; predict surprise versus consensus; at most 120 eligible prior outcomes per origin. No hyperparameter tuning.',
                   features=features, params=params, input_sha256=digest, results=results,
                   final_training_rows=len(final), final_training_end=final.release_date.max(), live=live,
                   limitations=['Repeatedly inspected historical window, not a new holdout.',
                                'Conditional historical source vintages and consensus.',
                                'Five baseline historical feature slots are entirely missing in this reconstruction.',
                                'The 74.1% figure belongs only to the archived hybrid direction replay.',
                                'Numeric direction can disagree with the hybrid; the number is not adjusted to force agreement.',
                                'Intervals use earlier out-of-sample errors and do not guarantee future coverage.'])
    assert hashlib.sha256(input_path.read_bytes()).hexdigest() == digest
    scored.to_csv(args.output/'monthly_predictions.csv', index=False)
    all_predictions.to_csv(args.output/'calibration_history.csv', index=False)
    (args.output/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(dict(results=results, live=live), indent=2), flush=True)


if __name__ == '__main__':
    main()
