"""Versioned evidence boundary; conditional history is never verified live evidence."""
from datetime import timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from urllib.parse import urlparse
import pandas as pd

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / 'contracts/compact-v1.json').read_text())
FEATURES = list(CONTRACT['features']) + list(CONTRACT['derived'])
MODEL_FEATURES = FEATURES + [f'{f}_age' for f in CONTRACT['features']]


def timestamp(value):
    t = pd.Timestamp(value)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError('Timezone-aware timestamp required')
    return t.tz_convert('UTC')


def cutoff_for_release(release_at, as_of=None):
    release = timestamp(release_at)
    day = release.tz_convert('America/New_York').date() - timedelta(days=1)
    cutoff = pd.Timestamp(f'{day} 20:00:00', tz='America/New_York').tz_convert('UTC')
    return min(cutoff, timestamp(as_of)) if as_of is not None else cutoff


def month_age(target, reference):
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(target)) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(reference)):
        raise ValueError('Explicit YYYY-MM reference and target required')
    return pd.Period(target, freq='M').ordinal - pd.Period(reference, freq='M').ordinal


def validate_observation(obs, target, cutoff, mode):
    feature = obs.get('feature')
    spec = CONTRACT['features'].get(feature)
    if spec is None: raise ValueError('unknown-feature')
    value = obs.get('value')
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value): raise ValueError('nonfinite-value')
    age = month_age(target, obs.get('reference_month'))
    if not spec['minAge'] <= age <= spec['maxAge']: raise ValueError('wrong-reference-period')
    if obs.get('target_month', target) != target: raise ValueError('wrong-target')
    published, captured = timestamp(obs.get('published_at')), timestamp(obs.get('captured_at'))
    if published > captured or published > cutoff or captured > cutoff: raise ValueError('late-evidence')
    if urlparse(obs.get('source_url', '')).scheme not in ('http', 'https'): raise ValueError('missing-source')
    if not re.fullmatch('[0-9a-f]{64}', obs.get('source_sha256', '')) or not obs.get('vintage'): raise ValueError('missing-provenance')
    units = obs.get('units')
    if units == spec['units']: normalized = float(value)
    elif units == 'jobs' and spec['units'] == 'thousands': normalized = value / 1000
    else: raise ValueError('wrong-units')
    if mode == 'verified':
        verification = obs.get('verification') or {}
        if verification.get('verifier') not in CONTRACT['verifiers'] or not verification.get('operator'):
            raise ValueError('unregistered-verifier')
        if not all(verification.get('check_results', {}).get(k) is True for k in CONTRACT['requiredVerificationChecks']):
            raise ValueError('unverified-extraction')
        if any(verification.get('binding', {}).get(k) != obs.get(k) for k in CONTRACT['attestationBindingFields']):
            raise ValueError('attestation-binding-mismatch')
        verified_at = timestamp(verification.get('verified_at'))
        if not captured <= verified_at <= cutoff: raise ValueError('late-verification')
    return normalized, age, captured


def json_safe(value):
    if isinstance(value, dict): return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value): return None
    if hasattr(value, 'item'):
        try: return json_safe(value.item())
        except (ValueError, TypeError): pass
    return value


def build_snapshot(origin, observations, mode='verified'):
    if mode not in ('verified', 'conditional'): raise ValueError('Unknown evidence mode')
    release, as_of = timestamp(origin['release_at']), timestamp(origin['as_of'])
    if as_of >= release: raise ValueError('Forecast generation is closed at release')
    month_age(origin['target_month'], origin['target_month'])
    if not origin.get('schedule_id'): raise ValueError('Explicit schedule version required')
    cutoff = cutoff_for_release(release, as_of)
    if mode == 'verified':
        announced, captured = timestamp(origin.get('schedule_announced_at')), timestamp(origin.get('schedule_captured_at'))
        if not announced <= captured <= cutoff: raise ValueError('Schedule evidence is late or inconsistent')
    values, ages, exclusions, chosen = dict.fromkeys(FEATURES), {}, [], {}
    for obs in observations:
        try:
            value, age, captured = validate_observation(obs, origin['target_month'], cutoff, mode)
            feature = obs['feature']
            published = timestamp(obs['published_at'])
            reference = obs['reference_month']
            rank = (reference, published, captured)
            if feature in chosen and chosen[feature][:2] == rank[:2] and values[feature] != value:
                raise ValueError('Conflicting observations at same capture time')
            # Newest reference period wins; then newest publication vintage and capture.
            if feature not in chosen or rank > chosen[feature]:
                values[feature], ages[feature], chosen[feature] = value, age, rank
        except (ValueError, TypeError, KeyError) as error:
            if str(error).startswith('Conflicting'): raise
            exclusions.append(dict(feature=obs.get('feature'), reason=str(error)))
    for feature, dependencies in CONTRACT['derived'].items():
        left, right = (values[f] for f in dependencies)
        if left is not None and right is not None: values[feature] = left - right
    coverage = sum(v is not None for v in values.values()) / len(values)
    model_values = {**values, **{f'{f}_age': ages.get(f) for f in CONTRACT['features']}}
    identity = dict(contract=CONTRACT['version'], target_month=origin['target_month'],
                    release_at=release.isoformat(), schedule_id=origin['schedule_id'],
                    as_of=as_of.isoformat(), cutoff=cutoff.isoformat(), mode=mode,
                    values=values, model_values=model_values, ages=ages, observations=json_safe(observations))
    identity['schedule_announced_at'] = origin.get('schedule_announced_at')
    identity['schedule_captured_at'] = origin.get('schedule_captured_at')
    return dict(**identity, coverage=coverage, exclusions=exclusions,
                ready=mode == 'verified' and values['current_consensus'] is not None and coverage >= CONTRACT['minimumCoverage'],
                snapshot_id=sha256(json.dumps(identity, sort_keys=True, allow_nan=False).encode()).hexdigest())
