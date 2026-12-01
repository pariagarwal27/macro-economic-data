"""Export existing audited historical rows for conditional NFP research.

This does not establish contemporaneous capture or certified historical vintages.
"""
import argparse
import json
import sqlite3
from pathlib import Path

import pandas as pd

import train_nfp_ridge as base
import train_compact_nfp_ridge as compact
import train_surprise_midas_ensemble as legacy
from pit_research import FEATURES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=base.ROOT / 'data/databases/nfp_new.sqlite3')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output directory')
    digest = base.hash_file(args.database)
    with sqlite3.connect(args.database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        raw = pd.read_sql_query('SELECT * FROM nfp_training ORDER BY target_month', db)
        data, checks, masks, audit_hashes = compact.build_inputs(db, raw)
    data = legacy.add_surprise_index(legacy.add_regime(data))
    predictors, _ = base.classify_columns(raw)
    original = [f for f in predictors + legacy.REGIME + ['surprise_lag_1', 'surprise_index_3m']
                if not f.lower().startswith('indeed_')]
    columns = list(dict.fromkeys(['target_month', 'release_date', 'target_actual'] + original + FEATURES))
    columns = [f for f in columns if f in data]
    args.output.mkdir(parents=True)
    data[columns].to_csv(args.output / 'conditional_inputs.csv', index=False)
    checks.to_csv(args.output / 'source_checks.csv', index=False)
    pd.DataFrame(masks).to_csv(args.output / 'masked_cells.csv', index=False)
    if base.hash_file(args.database) != digest:
        raise RuntimeError('Source database changed during reconstruction')
    metadata = {'database_sha256': digest, 'rows': len(data), 'features': columns[3:], 'original_candidates': original,
                'audit_hashes': audit_hashes, 'source': 'project historical database and existing audit masks',
                'status': 'conditional_reconstruction', 'consensus_verified_at_cutoff': False,
                'limitations': ['Historical vintage and exact publication time are not certified for all features.',
                                'Consensus snapshots have no independently verified cutoff.',
                                'Existing audit masks are not equivalent to contemporaneous captures.',
                                'Previously examined periods are diagnostic, not a new holdout.']}
    (args.output / 'metadata.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print(json.dumps({'rows': len(data), 'output': str(args.output), 'status': metadata['status']}))


if __name__ == '__main__':
    main()
