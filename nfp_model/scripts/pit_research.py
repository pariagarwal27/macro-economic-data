"""Run prequential NFP research using captured inputs and first-print records.

This is a shadow research workflow, not a live forecast or evidence verifier.
Every observation must be captured by its origin's cutoff; a capture does not
prove that the source value or stated publication time was extracted correctly.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from point_in_time_archive import load_snapshot, timestamp
from consensus_research import CORE
from train_nfp_ridge import make_pipeline
from train_surprise_midas_ensemble import make_lgb

FEATURES = list(dict.fromkeys(CORE + ['adp_current_change', 'adp_current_surprise']))
CONFIG = dict(window='rolling120', max_depth=2, num_leaves=4,
              min_child_samples=20, n_estimators=100, learning_rate=0.03)
MIN_TRAIN = 60
MIN_ERRORS = 12


def cutoff_for(release_at):
    release = timestamp(release_at).to_pydatetime().astimezone(ZoneInfo('America/New_York'))
    return timestamp(datetime.combine(release.date() - timedelta(days=1), time(20),
                                      tzinfo=ZoneInfo('America/New_York')))


def feature_snapshot(archive, target_month, cutoff):
    """Select latest captured feature vintage explicitly assigned to this origin."""
    target = pd.Period(target_month, freq='M')
    selected = {}
    for record in load_snapshot(archive, cutoff):
        name = record.get('feature')
        if record.get('target_month') != target_month or name not in FEATURES:
            continue
        reference = pd.Period(record['reference_month'], freq='M')
        if reference > target or (name == 'current_consensus' and reference != target):
            continue
        value = float(record['value'])
        if not math.isfinite(value):
            raise ValueError('Nonfinite archived value')
        key = (reference.ordinal, timestamp(record['published_at']), timestamp(record['captured_at']))
        if name in selected and key == selected[name][0] and value != selected[name][1]['value']:
            raise ValueError('Conflicting feature observations: ' + name)
        if name not in selected or key > selected[name][0]:
            selected[name] = (key, record)
    return {name: item[1] for name, item in selected.items()}


def interval_from_prior(forecast, errors, coverage=0.8):
    """Symmetric empirical interval from strictly earlier out-of-sample errors."""
    errors = np.asarray(errors, dtype=float)
    if len(errors) < MIN_ERRORS:
        return None
    rank = min(len(errors), math.ceil((len(errors) + 1) * coverage))
    radius = float(np.sort(np.abs(errors))[rank - 1])
    return {'lower': float(forecast - radius), 'upper': float(forecast + radius),
            'nominal_coverage': coverage, 'calibration_months': len(errors),
            'method': 'prior absolute out-of-sample errors, symmetric empirical interval'}


def run_research(archive, origins, available_at=None):
    """Origins contain target_month and release_at. Outcome is archived separately.

    First prints use feature `first_print`, reference_month=target_month and
    target_month=target_month. They become trainable only after publication AND
    capture; the operator must independently verify that they are first prints.
    """
    ordered = sorted(origins, key=lambda x: timestamp(x['release_at']))
    if len({x['target_month'] for x in ordered}) != len(ordered):
        raise ValueError('Duplicate target month')
    rows = []
    for origin in ordered:
        month = origin['target_month']
        pd.Period(month, freq='M')
        cutoff = cutoff_for(origin['release_at'])
        boundary = min(cutoff, timestamp(available_at)) if available_at is not None else cutoff
        selected = feature_snapshot(archive, month, boundary)
        if 'current_consensus' not in selected:
            rows.append(dict(target_month=month, release_at=origin['release_at'],
                             cutoff=cutoff.isoformat(), status='missing_consensus'))
            continue
        values = {k: float(v['value']) for k, v in selected.items()}
        # A source-captured first print must be available by this origin's cutoff.
        available = load_snapshot(archive, boundary)
        outcomes = {}
        for record in available:
            if record.get('feature') != 'first_print':
                continue
            m = record.get('target_month')
            if m != record.get('reference_month') or not m or m >= month:
                continue
            if m in outcomes and outcomes[m]['value'] != record['value']:
                raise ValueError('Conflicting first prints for ' + m)
            outcomes[m] = record
        training = [r for r in rows if r.get('inputs') and r['target_month'] in outcomes
                    and r['target_month'] < month and timestamp(r['release_at']) < cutoff
                    and timestamp(outcomes[r['target_month']]['published_at']) >= timestamp(r['release_at'])]
        training = training[-120:]
        predictions = {'consensus': values['current_consensus']}
        if len(training) >= MIN_TRAIN:
            x = pd.DataFrame([{f: r['inputs'].get(f, np.nan) for f in FEATURES} for r in training], columns=FEATURES)
            y = np.array([float(outcomes[r['target_month']]['value']) - r['inputs']['current_consensus'] for r in training])
            current = pd.DataFrame([{f: values.get(f, np.nan) for f in FEATURES}], columns=FEATURES)
            for name, model in [('compact_lightgbm', make_lgb(CONFIG)), ('compact_ridge', make_pipeline(1000.))]:
                model.fit(x, y)
                predictions[name] = values['current_consensus'] + float(model.predict(current)[0])
        forecasts = {}
        for name, prediction in predictions.items():
            prior_errors = [r['forecasts'][name]['value'] - float(outcomes[r['target_month']]['value'])
                            for r in rows if r.get('forecasts') and name in r['forecasts']
                            and r['target_month'] in outcomes
                            and timestamp(r['release_at']) < cutoff
                            and timestamp(outcomes[r['target_month']]['published_at']) >= timestamp(r['release_at'])]
            forecasts[name] = {'value': prediction, 'interval_80': interval_from_prior(prediction, prior_errors[-60:])}
        rows.append(dict(target_month=month, release_at=origin['release_at'], cutoff=cutoff.isoformat(),
                         status='research_only', training_rows=len(training), inputs=values,
                         source_records=selected, forecasts=forecasts))
    return {'forecasts': rows, 'limitations': [
        'Source capture and operator-supplied release times are not independently verified.',
        'Retrospective replay is not a forecast frozen before release.',
        'Empirical intervals do not guarantee coverage under changing conditions.',
        'No live promotion or model selection is performed.']}


def score_research(result, archive, as_of):
    """Score paired origin forecasts against captured first prints available as of time."""
    outcomes = {}
    for record in load_snapshot(archive, as_of):
        if record.get('feature') != 'first_print':
            continue
        month = record.get('target_month')
        if not month or month != record.get('reference_month'):
            continue
        if month in outcomes and outcomes[month]['value'] != record['value']:
            raise ValueError('Conflicting first prints for ' + month)
        outcomes[month] = record
    pairs = []
    for row in result['forecasts']:
        outcome = outcomes.get(row['target_month'])
        if not outcome or not row.get('forecasts') or timestamp(outcome['published_at']) < timestamp(row['release_at']):
            continue
        actual = float(outcome['value'])
        for name, forecast in row['forecasts'].items():
            interval = forecast['interval_80']
            error = forecast['value'] - actual
            pair = dict(target_month=row['target_month'], model=name, actual=actual,
                        forecast=forecast['value'], error=error,
                        consensus_error=row['forecasts']['consensus']['value'] - actual)
            if interval:
                lo, hi = interval['lower'], interval['upper']
                pair.update(covered=lo <= actual <= hi, width=hi - lo,
                            interval_score=(hi - lo) + 10 * max(lo - actual, 0) + 10 * max(actual - hi, 0))
            pairs.append(pair)
    summaries = {}
    for name in sorted({p['model'] for p in pairs}):
        group = [p for p in pairs if p['model'] == name]
        errors = np.array([p['error'] for p in group])
        baseline = np.array([p['consensus_error'] for p in group])
        intervals = [p for p in group if 'covered' in p]
        summaries[name] = dict(months=len(group), mae=float(np.mean(np.abs(errors))),
                               rmse=float(np.sqrt(np.mean(errors ** 2))), bias=float(np.mean(errors)),
                               paired_consensus_mae=float(np.mean(np.abs(baseline))),
                               interval_months=len(intervals),
                               interval_coverage=float(np.mean([p['covered'] for p in intervals])) if intervals else None,
                               mean_interval_width=float(np.mean([p['width'] for p in intervals])) if intervals else None,
                               mean_interval_score=float(np.mean([p['interval_score'] for p in intervals])) if intervals else None)
    return {'as_of': timestamp(as_of).isoformat(), 'models': summaries, 'pairs': pairs,
            'limitation': 'First-print identity and publication timestamps require independent verification.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--origins', type=Path, required=True, help='JSON array of target_month and timezone-aware release_at')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--score-as-of', help='Timezone-aware time through which captured outcomes may be scored')
    parser.add_argument('--freeze-current', action='store_true', help='Freeze the final origin before its cutoff using data captured so far')
    args = parser.parse_args()
    origins = json.loads(args.origins.read_text(encoding='utf-8'))
    now = datetime.now(timezone.utc)
    if args.freeze_current:
        if not origins:
            parser.error('At least one origin is required')
        latest = max(origins, key=lambda item: timestamp(item['release_at']))
        if timestamp(now) > cutoff_for(latest['release_at']):
            parser.error('The final origin is past its cutoff')
    result = run_research(args.archive, origins, available_at=now if args.freeze_current else None)
    if args.freeze_current:
        current = result['forecasts'][-1]
        if current.get('status') != 'research_only':
            parser.error('Cannot freeze without captured consensus')
        result['frozen_shadow'] = dict(current, generated_at=timestamp(now).isoformat(),
                                       status='prospective_shadow',
                                       calibration_provenance='Prior forecast errors are reconstructed retrospectively; source records require independent verification.')
    if args.score_as_of:
        result['score'] = score_research(result, args.archive, args.score_as_of)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)


if __name__ == '__main__':
    main()
