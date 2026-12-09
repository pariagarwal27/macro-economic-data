"""Fixed-recipe chronological ablation of the 56-input NFP LightGBM.

Research only. Run from the repository root; source databases stay read-only.
"""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import balanced_accuracy_score, brier_score_loss
from scipy.stats import binomtest

import train_compact_nfp_ridge as compact
from rebuild_nfp_direction import training_rows

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reconstruct(database, features):
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        raw = pd.read_sql_query('select * from nfp_training order by target_month', db)
        data, checks, events, _ = compact.build_inputs(db, raw)
        ces = pd.read_sql_query('select * from ces_industry_first_release', db)
        ism = pd.read_sql_query('select * from ism_source_observations', db)
    assert not data.target_month.duplicated().any()
    for sector, rows in ces.groupby('sector'):
        lookup = rows.set_index('reference_month')
        for idx, row in data.iterrows():
            previous = str(pd.Period(row.target_month, freq='M') - 1)
            if previous in lookup.index:
                source = lookup.loc[previous]
                if source.release_date < row.release_date:
                    data.loc[idx, 'ces_prev_' + sector] = source.change_thousands
    # Match the live builder: nonzero surprises, only outcomes published earlier.
    for idx, row in data.iterrows():
        past = data[(data.target_month < row.target_month) & (data.release_date < row.release_date)]
        surprises = (past.target_actual - past.current_consensus).dropna()
        surprises = surprises[surprises != 0]
        for window in [1, 3, 6, 12, 24]:
            recent = surprises.tail(window)
            data.loc[idx, f'prior_beat_rate_{window}'] = (recent > 0).mean() if len(recent) else np.nan
            data.loc[idx, f'prior_surprise_mean_{window}'] = recent.mean()
        for window in [6, 12]:
            data.loc[idx, f'prior_surprise_sd_{window}'] = surprises.tail(window).std()
        sign = int(surprises.iloc[-1] > 0) if len(surprises) else np.nan
        streak = 0
        for value in reversed(surprises.tolist()):
            if int(value > 0) != sign:
                break
            streak += 1
        data.loc[idx, 'prior_sign'] = sign
        data.loc[idx, 'prior_sign_streak'] = streak if len(surprises) else np.nan
    month = pd.to_datetime(data.release_date).dt.month
    data['release_month_sin'] = np.sin(2 * np.pi * month / 12)
    data['release_month_cos'] = np.cos(2 * np.pi * month / 12)
    for family in ['initial', 'continuing']:
        data[f'{family}_claims_relative_to_4w'] = (
            data[f'{family}_claims_latest'] / data[f'{family}_claims_4week_avg'].replace(0, np.nan) - 1)
    # Reconstruct available services components by reference month and release date.
    for feature, key in [('ism_services_business_activity', 'services_business_activity'),
                         ('ism_services_new_orders', 'services_new_orders')]:
        sources = ism[ism.series_key == key]
        for idx, row in data.iterrows():
            eligible = sources[(sources.reference_month <= row.target_month) &
                               (sources.release_timestamp_raw.fillna('9999') < row.release_date)]
            if len(eligible):
                data.loc[idx, feature] = eligible.sort_values('release_timestamp_raw').iloc[-1].actual
    missing = [f for f in features if f not in data]
    for feature in missing:
        data[feature] = np.nan
    # Indeed observation dates bound the reference period, but not publication vintage.
    indeed = [f for f in raw if f.startswith('indeed_') and f not in
              ['indeed_reference_week_start', 'indeed_reference_week_end',
               'indeed_latest_observation_date_revised', 'indeed_training_status']]
    revelio = [f for f in raw if f.startswith('rpls_') and f not in
               ['rpls_reference_month', 'rpls_release_timestamp']]
    cutoff_day = (pd.to_datetime(data.release_date) - pd.Timedelta(days=1)).dt.strftime('%Y-%m-%d')
    invalid_indeed = raw.indeed_latest_observation_date_revised.fillna('9999').str[:10] > cutoff_day
    data.loc[invalid_indeed, indeed] = np.nan
    checks.to_csv(OUTPUT / 'source_checks.csv', index=False)
    return data, indeed, revelio, missing, events


def score(frame, prediction):
    y = frame.actual_beat.to_numpy(int)
    p = frame[prediction].to_numpy(int)
    return dict(n=len(y), correct=int((p == y).sum()), accuracy_pct=float(100 * (p == y).mean()),
                balanced_accuracy_pct=float(100 * balanced_accuracy_score(y, p)))


def paired(frame, variant):
    baseline_ok = frame.baseline_call == frame.actual_beat
    variant_ok = frame[variant + '_call'] == frame.actual_beat
    wins = int((variant_ok & ~baseline_ok).sum())
    losses = int((baseline_ok & ~variant_ok).sum())
    return dict(gained_correct=wins, lost_correct=losses,
                delta_percentage_points=100 * (wins - losses) / len(frame),
                mcnemar_exact_p=float(binomtest(wins, wins + losses, .5).pvalue) if wins + losses else 1.)


def main():
    global OUTPUT
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    OUTPUT = args.output
    OUTPUT.mkdir(parents=True, exist_ok=False)
    database = ROOT / 'data/databases/nfp_new.sqlite3'
    inputs = [database, ROOT / 'results/unified_main_nfp/model.joblib',
              ROOT / 'results/active_nfp_direction_model.json']
    hashes = {str(p): digest(p) for p in inputs}
    bundle = joblib.load(inputs[1])
    features = bundle['features']
    assert len(features) == 56
    data, indeed, revelio, missing, events = reconstruct(database, features)
    variants = dict(baseline=features, plus_indeed=features + indeed,
                    plus_revelio=features + revelio, plus_both=features + indeed + revelio)
    saved = pd.read_csv(ROOT / 'results/unified_main_nfp/last58.csv')
    hybrid = pd.read_csv(ROOT / 'results/later_adp_breadth_correction.csv')
    rows, ledger = [], []
    for _, origin in data[data.target_month.isin(saved.month)].iterrows():
        train = training_rows(data, origin)
        assert len(train) >= 60
        assert (train.target_month < origin.target_month).all()
        assert (train.release_date < origin.release_date).all()
        labels = (train.target_actual > train.current_consensus).astype(int)
        row = dict(month=origin.target_month, release_date=origin.release_date,
                   actual_beat=int(origin.target_actual > origin.current_consensus),
                   training_n=len(train), latest_training_release=train.release_date.max(),
                   indeed_available=bool(origin[indeed].notna().any()),
                   revelio_available=bool(origin[revelio].notna().any()))
        for name, columns in variants.items():
            model = clone(bundle['model'])
            model.fit(train[columns].astype(float), labels)
            probability = float(model.predict_proba(origin[columns].to_frame().T.astype(float))[0, 1])
            row[name + '_probability'] = probability
            row[name + '_call'] = int(probability >= bundle['threshold'])
            ledger.append(dict(month=origin.target_month, variant=name,
                               training_n=len(train), indeed_training_n=int(train[indeed].notna().any(axis=1).sum()),
                               revelio_training_n=int(train[revelio].notna().any(axis=1).sum()),
                               used_added_features=[f for f, gain in zip(columns, model.booster_.feature_importance('gain'))
                                                    if gain > 0 and f not in features]))
        rows.append(row)
    frame = pd.DataFrame(rows).merge(saved[['month', 'forecast', 'score']], on='month', validate='one_to_one')
    frame = frame.merge(hybrid[['month', 'fixed']], on='month', validate='one_to_one')
    assert len(frame) == 58
    frame['archived_base_call'] = (frame.forecast == 'Beat').astype(int)
    frame['archived_hybrid_call'] = (frame.fixed == 'Beat').astype(int)
    summaries = {}
    for split, part in [('all58', frame), ('later33', frame[frame.month >= '2024-01']),
                        ('revelio_overlap', frame[frame.revelio_available])]:
        summaries[split] = {}
        for name in list(variants) + ['archived_base', 'archived_hybrid']:
            item = score(part, name + '_call')
            if name in variants:
                item['brier_score'] = float(brier_score_loss(part.actual_beat, part[name + '_probability']))
                item['paired_vs_retrained_baseline'] = paired(part, name)
            summaries[split][name] = item
    parity = dict(matching_calls=int((frame.baseline_call == frame.archived_base_call).sum()),
                  total=58, max_probability_difference=float(np.abs(frame.baseline_probability - frame.score).max()))
    final = data[data.target_actual.notna() & data.current_consensus.notna()].tail(120)
    final_y = (final.target_actual > final.current_consensus).astype(int)
    importance = []
    for name, columns in variants.items():
        model = clone(bundle['model'])
        model.fit(final[columns].astype(float), final_y)
        joblib.dump(dict(model=model, features=columns, threshold=bundle['threshold'],
                         training_end=str(final.release_date.max()), status='conditional_research_only'),
                    OUTPUT / (name + '.joblib'))
        for f, gain, splits in zip(columns, model.booster_.feature_importance('gain'), model.feature_importances_):
            importance.append(dict(variant=name, feature=f, gain=float(gain), splits=int(splits)))
    limitations = [
        'Historical 2021-12 through 2026-09 period was repeatedly inspected; no prospective performance claim.',
        'Indeed inputs are revised retrospective history, not original publication vintages.',
        'RPLS contains only 13 monthly observations; sparse history and min_child_samples=25 constrain learning.',
        'Publication dates are conditional; date-only timestamps do not certify original capture before the cutoff.',
        '56 feature names are retained. Unavailable measurements stay NaN; no fabricated data.',
        'Reconstructed baseline does not necessarily reproduce archived scores; paired ablations use the same reconstruction.',
        'Hybrid corrections are not refitted or applied to candidate outputs; archived hybrid is a separate reference.',
        'Final fitted artifacts include evaluation outcomes; their training-set predictions are never used for reported accuracy.'
    ]
    summary = dict(method='Exact saved LightGBM hyperparameters, 0.5 threshold, last 120 eligible prior outcomes at each origin; four input variants, no tuning.',
                   hyperparameters=bundle['model'].get_params(), variants=variants, source_hashes=hashes,
                   unavailable_reconstructed_columns=missing,
                   entirely_missing_baseline_features=[f for f in features if data[f].isna().all()],
                   baseline_parity=parity, results=summaries, limitations=limitations,
                   final_fit_rows=len(final), final_fit_end=str(final.release_date.max()))
    for path in inputs:
        assert digest(path) == hashes[str(path)], 'Source artifact modified'
    data.to_csv(OUTPUT / 'reconstructed_inputs.csv', index=False)
    frame.to_csv(OUTPUT / 'monthly_predictions.csv', index=False)
    pd.DataFrame(ledger).to_csv(OUTPUT / 'training_ledger.csv', index=False)
    pd.DataFrame(importance).to_csv(OUTPUT / 'feature_importance.csv', index=False)
    (OUTPUT / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(dict(parity=parity, missing=summary['entirely_missing_baseline_features'], results=summaries), indent=2), flush=True)


if __name__ == '__main__':
    main()
