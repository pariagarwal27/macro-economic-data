"""Freeze a compact shadow record with source-byte checks and no overwrite.

Evidence manifest is a JSON array of compact-contract observations; each also
requires source_path pointing to the raw source bytes. Verification attestations
must come from the configured extractor/operator, never capture alone.
"""
import argparse
import json
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import math

from nfp_input_contract import build_snapshot, MODEL_FEATURES, timestamp


def evaluate(artifact, values):
    if artifact['contract'] != 'nfp-compact-v1' or artifact['features'] != MODEL_FEATURES:
        raise ValueError('Feature contract mismatch')
    raw = [values.get(f) for f in MODEL_FEATURES]
    x = raw + [float(v is None) for v in raw]
    x = [artifact['medians'][i] if v is None else v for i,v in enumerate(x)]
    kind = artifact['candidate']['kind']
    if kind == 'tree':
        def walk(node):
            if 'leaf_value' in node: return node['leaf_value']
            return walk(node['left_child'] if x[node['split_feature']] <= float(node['threshold']) else node['right_child'])
        margin = sum(walk(t['tree_structure']) for t in artifact['trees'])
    else:
        margin = artifact['intercept'] + sum((v-artifact['mean'][i])/artifact['scale'][i]*artifact['coefficients'][i] for i,v in enumerate(x))
        if kind == 'ridge': margin /= artifact['residual_scale']
        elif kind != 'logistic': raise ValueError('Unknown estimator')
    return 1/(1+math.exp(-max(-35,min(35,margin))))


def freeze(artifact, origin, observations, output, now=None):
    now = timestamp(now or datetime.now(timezone.utc).isoformat())
    if timestamp(origin['as_of']) != now:
        raise ValueError('A prospective freeze must use the actual generation timestamp')
    claimed_hash=artifact.get('artifact_sha256')
    hash_payload={k:v for k,v in artifact.items() if k!='artifact_sha256'}
    actual_hash=hashlib.sha256(json.dumps(hash_payload,sort_keys=True,allow_nan=False).encode()).hexdigest()
    if claimed_hash != actual_hash: raise ValueError('Compact artifact hash mismatch')
    for observation in observations:
        source = Path(observation['source_path'])
        if hashlib.sha256(source.read_bytes()).hexdigest() != observation['source_sha256']:
            raise ValueError('Raw source hash mismatch')
    snapshot = build_snapshot(origin, observations)
    probability = evaluate(artifact, snapshot['model_values'])
    record = dict(generated_at=now.isoformat(), snapshot=snapshot,
        artifact=actual_hash, model=artifact['candidate']['name'],
        training_status=artifact['status'], training_end=artifact['training_end'],
        research_probability=probability,
        research_direction='Beat' if probability >= artifact['threshold'] else 'Miss',
        verified_call=False, production_allowed=False,
        status='frozen-prospective-shadow; conditional training; not promoted')
    if not snapshot['ready']:
        raise ValueError('Verified consensus and minimum input coverage required to freeze a shadow call')
    if timestamp(artifact['training_end']+'T23:59:00Z') >= timestamp(snapshot['cutoff']):
        raise ValueError('Training outcomes do not precede forecast cutoff')
    # Exclusive creation prevents rewriting an earlier call after seeing outcomes.
    with Path(output).open('x', encoding='utf-8') as file:
        json.dump(record, file, indent=2, allow_nan=False)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('artifact','origin','evidence','output'): parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    artifact, origin, observations = (json.loads(path.read_text(encoding='utf-8')) for path in (args.artifact,args.origin,args.evidence))
    now = datetime.now(timezone.utc).isoformat()
    origin['as_of'] = now
    freeze(artifact,origin,observations,args.output,now)
    print(f'Frozen conditional shadow record: {args.output}')


if __name__ == '__main__': main()
