"""Conditional NFP rebuild: nested prior-only selection, no automatic promotion.

Run from repository root: python nfp_model/scripts/rebuild_nfp_direction.py --output NEW_DIRECTORY
Historical provider matching does not certify original vintages or consensus cutoffs.
"""
import argparse
import hashlib
import importlib.metadata
import json
import html
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from nfp_input_contract import CONTRACT, FEATURES as VALUE_FEATURES, MODEL_FEATURES, cutoff_for_release

ROOT = Path(__file__).resolve().parents[1]
FEATURES = MODEL_FEATURES
# Frozen registry: no settings are selected by looking at the outer result.
CANDIDATES = [dict(name='logistic', kind='logistic', balanced=False),
              dict(name='logistic_balanced', kind='logistic', balanced=True),
              dict(name='tree', kind='tree', balanced=False),
              dict(name='tree_balanced', kind='tree', balanced=True),
              dict(name='tree_recency', kind='tree', balanced=True, half_life=24),
              dict(name='ridge_surprise', kind='ridge', balanced=False)]
THRESHOLDS = (.40, .45, .50, .55, .60, .65)


def file_hash(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def origin_cutoff(row):
    # Historical calendar only contains a date. Eventual release date is conditional.
    release = row.get('release_at')
    if not isinstance(release, str):
        release = pd.Timestamp(str(row.release_date)[:10] + ' 08:30', tz='America/New_York').isoformat()
    return cutoff_for_release(release)


def training_rows(data, origin):
    cutoff = origin_cutoff(origin)
    if 'release_at' in data:
        released = pd.to_datetime(data.release_at, utc=True)
    else:
        # Daily outcome timestamps are admitted only on earlier calendar days.
        released = pd.to_datetime(data.release_date.astype(str).str[:10] + 'T23:59:00Z', utc=True)
    eligible = ((data.target_month < origin.target_month) & (released < cutoff)
                & data.target_actual.notna() & data.current_consensus.notna())
    return data.loc[eligible].tail(120)


def repair_dependents(data):
    result = data.copy()
    if {'adp_current_change','adp_current_consensus','adp_current_surprise'} <= set(result.columns):
        valid = result.adp_current_change.notna() & result.adp_current_consensus.notna()
        result['adp_current_surprise'] = (result.adp_current_change - result.adp_current_consensus).where(valid)
    for derived in ('adp_current_surprise', 'adp_change_from_previous', 'adp_average_last_3_months'):
        if derived in result: result.loc[result.adp_current_change.isna(), derived] = np.nan
    if {'adp_current_change','adp_previous_change','adp_change_from_previous'} <= set(result.columns):
        result['adp_change_from_previous'] = (result.adp_current_change-result.adp_previous_change).where(
            result.adp_current_change.notna() & result.adp_previous_change.notna())
    for feature, deps in CONTRACT['derived'].items():
        result[feature] = result[deps[0]] - result[deps[1]]
    for feature in VALUE_FEATURES:
        if feature + '_age' in result:
            result.loc[result[feature].isna(), feature + '_age'] = np.nan
    return result


def prepare_history(database):
    import train_compact_nfp_ridge as compact
    with sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        raw = pd.read_sql('select * from nfp_training order by target_month', conn)
        data, checks, events, hashes = compact.build_inputs(conn, raw)
    if data.target_month.duplicated().any(): raise ValueError('Duplicate target months')
    # Rebuild NFP lags from only outcomes already published at each cutoff.
    ledger = []
    for idx, row in data.iterrows():
        cutoff = origin_cutoff(row)
        eligible = raw[(raw.target_month < row.target_month) & (raw.release_date < str(cutoff.date()))]
        prev = eligible.tail(1)
        data.loc[idx, 'previous_nfp'] = prev.target_actual.iloc[0] if len(prev) else np.nan
        data.loc[idx, 'previous_surprise'] = (prev.target_actual - prev.current_consensus).iloc[0] if len(prev) else np.nan
        data.loc[idx, 'average_previous_3_months'] = eligible.target_actual.tail(3).mean() if len(eligible) >= 3 else np.nan
        for feature, spec in CONTRACT['features'].items():
            prefix = ('ism_services' if feature.startswith('ism_services') else 'ism_mfg' if feature.startswith('ism_mfg') else
                      'jolts' if feature.startswith('jolts') else 'ces_hours' if feature.startswith('ces_') else None)
            if prefix:
                reference = row.get(prefix + '_reference_month')
            elif feature in ('previous_nfp', 'previous_surprise', 'average_previous_3_months'):
                reference = prev.target_month.iloc[0] if len(prev) else None
            elif 'claims' in feature:
                # The existing source audit records the latest contributing claim week.
                # This is an age proxy for the four-week aggregate, not a vintage timestamp.
                field = 'initial_claims_reference_week' if feature.startswith('initial_') else 'continuing_claims_reference_week'
                week = row.get(field)
                reference = pd.Timestamp(week).strftime('%Y-%m') if isinstance(week, str) and week else None
            else:
                reference = row.target_month
            try: age = pd.Period(row.target_month, freq='M').ordinal - pd.Period(reference, freq='M').ordinal if isinstance(reference, str) else np.nan
            except ValueError: age = np.nan
            if not spec['minAge'] <= age <= spec['maxAge'] and 'claims' not in feature:
                data.loc[idx, feature] = np.nan
            value = data.loc[idx, feature]
            data.loc[idx, feature + '_age'] = age if pd.notna(value) else np.nan
            ledger.append(dict(target_month=row.target_month, feature=feature, reference_month=reference,
                               age_months=age, available=bool(pd.notna(value)), status='conditional-week-age-proxy' if 'claims' in feature else 'conditional-provider-history'))
    data = repair_dependents(data)
    return data, checks, pd.DataFrame(ledger), events, hashes


def make_model(config):
    if config['kind'] == 'tree':
        estimator = LGBMClassifier(n_estimators=60, max_depth=2, num_leaves=3,
            learning_rate=.03, min_child_samples=20, reg_lambda=12, n_jobs=1,
            random_state=17, verbosity=-1, class_weight='balanced' if config['balanced'] else None)
        return make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True, add_indicator=False), estimator)
    estimator = (Ridge(alpha=1000) if config['kind'] == 'ridge' else
                 LogisticRegression(C=.05, max_iter=2000, class_weight='balanced' if config['balanced'] else None))
    return make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(), estimator)


def matrix(frame):
    # Explicit flags are stable even for columns that were fully missing in training.
    x = frame[FEATURES].astype(float).to_numpy()
    return np.column_stack([x, np.isnan(x).astype(float)])


def fit_predict(train, origin, config, prior):
    model = make_model(config)
    labels = (train.target_actual > train.current_consensus).astype(int)
    target = train.target_actual - train.current_consensus if config['kind'] == 'ridge' else labels
    kwargs = {}
    if config.get('half_life'):
        ages = pd.Period(origin.target_month, freq='M').ordinal - np.array([pd.Period(m, freq='M').ordinal for m in train.target_month])
        weights = np.exp2(-ages / config['half_life'])
        kwargs['lgbmclassifier__sample_weight'] = weights / weights.mean()
    model.fit(matrix(train), target, **kwargs)
    residual_scale = None
    if config['kind'] == 'ridge':
        # Calibration scale uses earlier OOF residuals; fixed fallback is preregistered.
        errors = [x['ridge_error'] for x in prior[-60:] if 'ridge_error' in x]
        residual_scale = max(float(np.std(errors, ddof=1)), 1.) if len(errors) >= 12 else 100.
        surprise = float(model.predict(matrix(origin.to_frame().T))[0])
        probability = float(1 / (1 + np.exp(-np.clip(surprise / residual_scale, -35, 35))))
    else:
        probability = float(model.predict_proba(matrix(origin.to_frame().T))[0, 1])
    return probability, model, residual_scale


def select(prior, candidates):
    if len(prior) < 24: return candidates[0]['name'], .5, False
    prior = prior[-48:]
    y = np.array([p['actual_above'] for p in prior])
    # Baseline predictions are made from each origin's prior training majority.
    baseline = np.mean(y == np.array([p['baseline_call'] for p in prior]))
    eligible = []
    for order, config in enumerate(candidates):
        p = np.array([r[config['name']] for r in prior])
        for t in THRESHOLDS:
            pred = p >= t
            if np.mean(pred == y) >= baseline:
                eligible.append((float(balanced_accuracy_score(y, pred)), -float(brier_score_loss(y, p)),
                                 -order, -abs(t-.5), config['name'], t))
    if not eligible: return candidates[0]['name'], .5, False
    best = max(eligible)
    return best[-2], best[-1], True


def replay(data, candidates=CANDIDATES, start='2010-01'):
    records = []
    for _, origin in data[data.target_month >= start].iterrows():
        if pd.isna(origin.target_actual) or pd.isna(origin.current_consensus): continue
        train = training_rows(data, origin)
        if len(train) < 60 or (train.target_actual > train.current_consensus).nunique() < 2: continue
        cutoff = origin_cutoff(origin)
        # Even already computed forecasts cannot validate until the result is public.
        prior = [r for r in records if pd.Timestamp(r['outcome_at']) < cutoff]
        selected, threshold, qualified = select(prior, candidates)
        record = dict(target_month=origin.target_month, release_date=str(origin.release_date)[:10],
            outcome_at=(str(origin.get('release_at')) if isinstance(origin.get('release_at'), str) else str(origin.release_date)[:10]+'T23:59:00Z'),
            cutoff=cutoff.isoformat(), actual_above=int(origin.target_actual > origin.current_consensus),
            actual=float(origin.target_actual), consensus=float(origin.current_consensus),
            tie=bool(origin.target_actual == origin.current_consensus), training_rows=len(train),
            latest_training_release=str(train.release_date.max()), baseline_call=int((train.target_actual > train.current_consensus).mean() >= .5),
            baseline_probability=float((train.target_actual > train.current_consensus).mean()),
            selected=selected, threshold=threshold, validation_qualified=qualified,
            coverage=float(origin[VALUE_FEATURES].notna().mean()))
        for config in candidates:
            probability, model, scale = fit_predict(train, origin, config, prior)
            record[config['name']] = probability
            if config['kind'] == 'ridge':
                surprise = float(model.predict(matrix(origin.to_frame().T))[0])
                record['ridge_error'] = float(origin.target_actual - origin.current_consensus - surprise)
        record['probability'] = record[selected]
        record['prediction'] = int(record['probability'] >= threshold)
        records.append(record)
    return pd.DataFrame(records)


def metrics(y, p, call=None):
    y, p = np.array(y, int), np.array(p, float)
    call = (p >= .5).astype(int) if call is None else np.array(call, int)
    tn, fp, fn, tp = confusion_matrix(y, call, labels=[0, 1]).ravel()
    return dict(months=len(y), correct=int(np.sum(y == call)), accuracy=float(np.mean(y == call)),
        balanced_accuracy=float((tp/(tp+fn) + tn/(tn+fp))/2) if tp+fn and tn+fp else None,
        beat_recall=float(tp/(tp+fn)) if tp+fn else None, miss_recall=float(tn/(tn+fp)) if tn+fp else None,
        beat_precision=float(tp/(tp+fp)) if tp+fp else None, miss_precision=float(tn/(tn+fn)) if tn+fn else None,
        confusion=dict(correct_miss=int(tn), false_beat=int(fp), false_miss=int(fn), correct_beat=int(tp)),
        brier=float(brier_score_loss(y, p)))


def block_interval(differences, seed=17):
    x = np.asarray(differences, float)
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(2000):
        starts = rng.integers(0, len(x), size=(len(x)+2)//3)
        ids = np.concatenate([(s+np.arange(3)) % len(x) for s in starts])[:len(x)]
        draws.append(float(x[ids].mean()))
    return np.quantile(draws, [.025, .975]).tolist()


def export_candidate(model, config, threshold, scale, training, output):
    steps = list(model.named_steps.values())
    artifact = dict(schema_version=1, contract=CONTRACT['version'], features=FEATURES,
        feature_names=FEATURES+[f'{f}_missing' for f in FEATURES], candidate=config,
        medians=steps[0].statistics_.tolist(), threshold=threshold, training_end=training.release_date.max(),
        status='conditional-research-only', production_allowed=False, residual_scale=scale)
    if config['kind'] == 'tree': artifact['trees'] = steps[-1].booster_.dump_model()['tree_info']
    else:
        artifact.update(mean=steps[1].mean_.tolist(), scale=steps[1].scale_.tolist(),
                        coefficients=np.ravel(steps[-1].coef_).tolist(), intercept=float(np.ravel(steps[-1].intercept_)[0]))
    probes = training.tail(3).copy()
    probes.loc[probes.index[-1], FEATURES[0]] = np.nan
    x = matrix(probes)
    if config['kind'] == 'ridge': p = 1/(1+np.exp(-np.clip(model.predict(x)/scale, -35, 35)))
    else: p = model.predict_proba(x)[:, 1]
    artifact['probes'] = [dict(values={f: float(row[f]) if pd.notna(row[f]) else None for f in FEATURES}, probability=float(prob)) for (_, row), prob in zip(probes.iterrows(), p)]
    artifact['artifact_sha256'] = hashlib.sha256(json.dumps(artifact, sort_keys=True, allow_nan=False).encode()).hexdigest()
    output.write_text(json.dumps(artifact, indent=2, allow_nan=False), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=ROOT/'data/databases/nfp_new.sqlite3')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--fit-as-of', required=True, help='Timezone-aware artifact fit time; not a forecast origin')
    args = parser.parse_args()
    if args.output.exists(): raise FileExistsError('Use a new output directory')
    before = file_hash(args.database)
    data, checks, coverage, events, source_hashes = prepare_history(args.database)
    predictions = replay(data)
    if file_hash(args.database) != before: raise RuntimeError('Database changed during replay')
    frozen = pd.read_csv(ROOT/'results/unified_main_nfp/last58.csv')
    matched = predictions.merge(frozen[['month','score','forecast']], left_on='target_month', right_on='month')
    report = {}
    for label, part in [('all',predictions), ('matched58',matched), ('2024_onward',predictions[predictions.target_month >= '2024-01'])]:
        report[label] = dict(selected=metrics(part.actual_above, part.probability, part.prediction),
                             baseline=metrics(part.actual_above, part.baseline_probability, part.baseline_call),
                             candidates={c['name']: metrics(part.actual_above,part[c['name']]) for c in CANDIDATES},
                             low_coverage_origins=int((part.coverage < .8).sum()), ties=int(part.tie.sum()))
    report['frozen_matched'] = metrics(matched.actual_above, matched.score, matched.forecast == 'Beat')
    selected, old = report['matched58']['selected'], report['frozen_matched']
    screen = selected['accuracy'] > old['accuracy'] and selected['miss_recall'] > old['miss_recall'] and selected['beat_recall'] >= .75
    paired = (matched.prediction == matched.actual_above).astype(int) - ((matched.forecast == 'Beat') == matched.actual_above).astype(int)
    report['accuracy_gain_95_block_bootstrap'] = block_interval(paired)
    report['yearly'] = {str(year): metrics(p.actual_above,p.probability,p.prediction) for year,p in predictions.groupby(predictions.target_month.str[:4])}
    from nfp_input_contract import timestamp
    fit_at = timestamp(args.fit_as_of)
    released = pd.to_datetime(data.release_date.astype(str).str[:10] + 'T23:59:00Z', utc=True)
    training = data[(released < fit_at) & data.current_consensus.notna() & data.target_actual.notna()].tail(120)
    if len(training) < 60: raise ValueError('Insufficient outcomes at artifact fit time')
    last = training.iloc[-1]
    # The deployable fit is after the final observed outcome, never used in historical scoring.
    next_month = str(pd.Period(last.target_month, freq='M')+1)
    origin = last.copy(); origin['target_month']=next_month
    prior = [r for r in predictions.to_dict('records') if pd.Timestamp(r['outcome_at']) < fit_at]
    name, threshold, qualified = select(prior,CANDIDATES)
    config = next(c for c in CANDIDATES if c['name']==name)
    _, model, scale = fit_predict(training, origin, config, prior)
    args.output.mkdir(parents=True)
    export_candidate(model,config,threshold,scale,training,args.output/'candidate.json')
    predictions.to_csv(args.output/'predictions.csv',index=False)
    coverage.to_csv(args.output/'input_coverage.csv',index=False)
    checks.to_csv(args.output/'provider_checks.csv',index=False)
    matched.to_csv(args.output/'matched_frozen.csv',index=False)
    summary = dict(status='conditional-research; reused history; production disabled', database_sha256=before,
        contract_sha256=file_hash(ROOT/'contracts/compact-v1.json'), source_hashes=source_hashes,
        candidates=CANDIDATES, thresholds=THRESHOLDS, final_candidate=name, final_threshold=threshold,
        fit_as_of=fit_at.isoformat(), validation_qualified=qualified, replacement_screen_passed=bool(screen), promoted=False,
        metrics=report, audit_events=events,
        dependencies={p:importlib.metadata.version(p) for p in ('numpy','pandas','scikit-learn','lightgbm')},
        limitations=['Eventual release dates are conditional; historical schedule snapshots are absent.',
                     'Provider checks do not verify original source vintages or consensus cutoff snapshots.',
                     'Readiness coverage is reported without excluding low-coverage origins from accuracy.',
                     'Ridge sigmoid probabilities are heuristic; probability calibration is not established.',
                     'No untouched historical holdout remains; prospective frozen forecasts are required.'])
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False,default=str),encoding='utf-8')
    comparison = pd.DataFrame({name:metrics(matched.actual_above,matched[name]) for name in [c['name'] for c in CANDIDATES]}).T
    comparison.loc['chronological_selector'] = pd.Series(report['matched58']['selected'])
    comparison.loc['frozen_model'] = pd.Series(old)
    comparison.loc['prior_majority'] = pd.Series(report['matched58']['baseline'])
    visible = ['months','correct','accuracy','balanced_accuracy','beat_recall','miss_recall','brier']
    months = matched[['target_month','release_date','actual','consensus','forecast','score','selected','threshold','probability','prediction','actual_above','coverage']].copy()
    months['new_call'] = np.where(months.prediction == 1,'Beat','Miss')
    months['old_correct'] = (months.forecast == 'Beat') == (months.actual_above == 1)
    months['new_correct'] = months.prediction == months.actual_above
    months.to_csv(args.output/'monthly_failure_comparison.csv',index=False)
    from train_below_consensus_research import REVIEW_NOTES
    failures = months[~months.old_correct].copy()
    failures['retrospective_context'] = [REVIEW_NOTES.get(m,('No independently verified case-specific cause.','unknown'))[0] for m in failures.target_month]
    failures.to_csv(args.output/'every_original_failure.csv',index=False)
    doc = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>NFP chronological rebuild</title>
<style>body{{font:15px system-ui;max-width:1500px;margin:32px auto;padding:0 24px;color:#183044}}table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{padding:8px;border-bottom:1px solid #ddd;text-align:left}}.scroll{{overflow:auto}}.notice{{padding:16px;background:#fff0d5}}</style>
<h1>NFP input repair and chronological rebuild</h1><p class="notice">No model promoted. Replacement screen passed: {screen}. Conditional historical data; no untouched holdout; future accuracy unestablished.</p>
<p>Training and model selection use only outcomes available before each cutoff. All eligible origins are scored, including low coverage. Default final cutoff: 8 p.m. New York, day before release.</p>
<h2>Matched 58 releases</h2><div class="scroll">{comparison[visible].to_html(float_format=lambda x:f'{x:.4f}',border=0)}</div>
<p>Paired accuracy gain 95% three-month block bootstrap interval: {report['accuracy_gain_95_block_bootstrap']}. Reused history limits interpretation.</p>
<h2>Every original failure</h2><p>Existing retrospective context is not independently reverified and does not prove why the forecast failed. It was never used as a predictor.</p><div class="scroll">{failures.to_html(index=False,border=0)}</div>
<h2>Every matched month</h2><div class="scroll">{months.to_html(index=False,border=0)}</div>
<h2>Limits</h2><ul>{''.join('<li>'+html.escape(x)+'</li>' for x in summary['limitations'])}</ul>
<p>See summary.json, predictions.csv, input_coverage.csv and provider_checks.csv for complete results and source gaps.</p></html>'''
    (args.output/'report.html').write_text(doc,encoding='utf-8')
    print(json.dumps(dict(final_candidate=name,replacement_screen_passed=bool(screen),matched58=report['matched58'],frozen=old),indent=2))


if __name__ == '__main__': main()
