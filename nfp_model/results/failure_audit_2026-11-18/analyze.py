"""Exploratory failure audit. Does not modify or promote the dashboard model."""
import json
import sqlite3
import sys
import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'nfp_model/scripts'))
from train_below_consensus_research import REVIEW_NOTES, BASE_FEATURES


def score(y, p, threshold=.5):
    y, p = np.asarray(y), np.asarray(p)
    pred = p >= threshold
    return dict(n=len(y), accuracy=float(np.mean(pred == y)),
                balanced_accuracy=float(balanced_accuracy_score(y, pred)),
                beat_recall=float(np.mean(pred[y == 1])),
                miss_recall=float(np.mean(~pred[y == 0])),
                brier=float(brier_score_loss(y, p)))


def main():
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-audited', action='store_true')
    args = parser.parse_args()
    if args.source_audited:
        OUT = OUT / 'source_audited'
        OUT.mkdir(exist_ok=True)
    with sqlite3.connect(ROOT / 'nfp_model/data/databases/nfp_new.sqlite3') as conn:
        data = pd.read_sql('select * from nfp_training order by target_month', conn)
        if args.source_audited:
            import train_compact_nfp_ridge as compact_builder
            data, *_ = compact_builder.build_inputs(conn, data)
    frozen = pd.read_csv(ROOT / 'nfp_model/results/unified_main_nfp/last58.csv')
    bundle = joblib.load(ROOT / 'nfp_model/results/unified_main_nfp/model.joblib')
    importance = pd.DataFrame(dict(feature=bundle['features'],
        gain=bundle['model'].booster_.feature_importance('gain'),
        splits=bundle['model'].booster_.feature_importance('split'))).sort_values('gain', ascending=False)
    importance.to_csv(OUT / 'frozen_feature_importance.csv', index=False)
    # All derived histories exclude outcomes published on the same release date.
    for idx, row in data.iterrows():
        past = data[(data.target_month < row.target_month) & (data.release_date < row.release_date)]
        surprises = (past.target_actual - past.current_consensus).dropna()
        for window in (3, 12):
            data.loc[idx, f'prior_beat_{window}'] = (surprises.tail(window) > 0).mean()
        data.loc[idx, 'consensus_vs_trend'] = row.current_consensus - past.target_actual.tail(3).mean()
        data.loc[idx, 'adp_vs_consensus'] = row.adp_current_change - row.current_consensus
    compact = BASE_FEATURES + ['consensus_vs_trend', 'adp_vs_consensus']
    history = compact + ['prior_beat_3', 'prior_beat_12']
    configs = [('compact_lgb', compact, 'tree', False, None),
               ('balanced_lgb', compact, 'tree', True, None),
               ('recency_balanced_lgb', compact, 'tree', True, 24),
               ('balanced_logistic', compact, 'logistic', True, None),
               ('history_balanced_lgb', history, 'tree', True, None)]
    records = []
    for _, origin in data[data.target_month >= '2017-01'].iterrows():
        train = data[(data.target_month < origin.target_month) & (data.release_date < origin.release_date)
                     & data.target_actual.notna() & data.current_consensus.notna()].tail(120)
        if len(train) < 60 or pd.isna(origin.target_actual) or pd.isna(origin.current_consensus):
            continue
        labels = (train.target_actual > train.current_consensus).astype(int)
        record = dict(month=origin.target_month, releaseDate=origin.release_date,
                      actual_above=int(origin.target_actual > origin.current_consensus),
                      training_rows=len(train), latest_training_release=train.release_date.max(),
                      prior_rate=float(labels.mean()))
        assert train.release_date.max() < origin.release_date
        for name, features, kind, balanced, half in configs:
            if kind == 'tree':
                model = LGBMClassifier(n_estimators=60, max_depth=2, num_leaves=3,
                    learning_rate=.03, min_child_samples=20, reg_lambda=12,
                    class_weight='balanced' if balanced else None, n_jobs=1,
                    random_state=17, verbosity=-1)
            else:
                model = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True),
                    StandardScaler(), LogisticRegression(C=.05, class_weight='balanced', max_iter=2000))
            kwargs = {}
            if half:
                age = pd.Period(origin.target_month, freq='M').ordinal - np.array([
                    pd.Period(v, freq='M').ordinal for v in train.target_month])
                weights = np.exp2(-age / half)
                kwargs['sample_weight'] = weights / weights.mean()
            model.fit(train[features].astype(float), labels, **kwargs)
            record[name] = float(model.predict_proba(pd.DataFrame([origin[features].astype(float)], columns=features))[0, 1])
        records.append(record)
    predictions = pd.DataFrame(records)
    # Threshold selection uses only already released out-of-fold predictions.
    # Rank by balanced accuracy; no threshold is selected from future errors.
    for idx, origin in predictions.iterrows():
        past = predictions[predictions.releaseDate < origin.releaseDate].tail(48)
        for name, *_ in configs:
            threshold = .5
            if len(past) >= 24 and past.actual_above.nunique() == 2:
                threshold = max((.40, .45, .50, .55, .60, .65), key=lambda t: (
                    balanced_accuracy_score(past.actual_above, past[name] >= t), -abs(t-.5)))
            predictions.loc[idx, name+'_threshold'] = threshold
            predictions.loc[idx, name+'_adaptive_call'] = int(origin[name] >= threshold)
    predictions.to_csv(OUT / 'walk_forward_predictions.csv', index=False)
    summaries = {}
    for period, part in [('2017_onward', predictions), ('matched58', predictions[predictions.month.isin(frozen.month)]),
                         ('2024_onward', predictions[predictions.month >= '2024-01'])]:
        summaries[period] = {}
        for name, *_ in configs:
            summaries[period][name] = score(part.actual_above, part[name])
            adaptive = part[name+'_adaptive_call'].to_numpy(int)
            # Brier remains calculated on probabilities, not hard calls.
            metric = score(part.actual_above, part[name])
            metric.update(accuracy=float(np.mean(adaptive == part.actual_above)),
                balanced_accuracy=float(balanced_accuracy_score(part.actual_above, adaptive)),
                beat_recall=float(np.mean(adaptive[part.actual_above == 1] == 1)),
                miss_recall=float(np.mean(adaptive[part.actual_above == 0] == 0)))
            summaries[period][name+'_adaptive'] = metric
        summaries[period]['always_beat'] = score(part.actual_above, np.ones(len(part)))
        summaries[period]['prior_rate'] = score(part.actual_above, part.prior_rate)
    failures = frozen[frozen.correct == False].merge(data, left_on='month', right_on='target_month', suffixes=('', '_input'))
    failures['retrospective_context'] = [REVIEW_NOTES.get(m, ('No verified case-specific narrative; inspect contemporaneous sector evidence.', 'unresolved'))[0] for m in failures.month]
    failures['context_status'] = 'Existing retrospective review notes; not independently reverified; not predictive causal proof'
    failures = failures.merge(predictions, on='month', suffixes=('', '_candidate'))
    failures.to_csv(OUT / 'every_wrong_month.csv', index=False)
    timing = []
    for feature, timestamp in [('jolts', 'jolts_release_timestamp'), ('ism_mfg', 'ism_mfg_release_timestamp'),
                               ('ism_services', 'ism_services_release_timestamp'), ('ces_hours', 'ces_hours_release_date')]:
        for _, row in data.iterrows():
            stamp = row[timestamp]
            if pd.isna(stamp): continue
            # Date comparison alone cannot certify same-day availability.
            if str(stamp)[:10] >= row.release_date:
                timing.append(dict(month=row.target_month, family=feature, source_timestamp=stamp,
                                   nfp_release_date=row.release_date, issue='same-day-or-later; exact cutoff verification required'))
    pd.DataFrame(timing).to_csv(OUT / 'timing_flags.csv', index=False)
    result = dict(status='exploratory; historical vintages conditional; no untouched holdout; no promotion',
                  frozen_metrics=score((frozen.actual > frozen.consensus).astype(int), frozen.score),
                  wrong_months=failures.month.tolist(), zero_gain_features=int((importance.gain == 0).sum()),
                  timing_flags=len(timing), experiments=summaries)
    (OUT / 'summary.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
