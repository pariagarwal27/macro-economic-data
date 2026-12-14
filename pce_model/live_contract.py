"""Versioned source contract. Audited live sources and legacy replay are distinct."""
from pathlib import Path
import json
import hashlib

ROOT=Path(__file__).resolve().parent
MODEL_ID='pce-component-selected-audited-live-v1'
PAPER='https://www.chicagofed.org/publications/chicago-fed-letter/2026/529'
# Reviewed public-API availability at deployment; this is not a blanket fallback
# for sources missing during a new release. Public item titles alone do not
# establish an available national index. Preserve the retained history bridge.
PUBLIC_SOURCE_GAPS={54:'New motorcycle public series ended in 2000 (replication source note).',
    130:'Public film/supplies index has no captured observations after October 2016.',
    220:'Public photo-processing index has no captured observations after December 2020.',
    221:'Public photographer-fee index has no captured observations after November 2020.',
    330:'Public household-item-repair index has no captured observations after July 2024.',
    331:'Public household-item-repair index has no captured observations after July 2024.',
    332:'Public household-operations index has no captured observations after October 2024.'}


def production_contract():
    rows=json.loads((ROOT/'mapping_audit_results/mapping.json').read_text())
    legacy_rows={r['line']:r for r in json.loads((ROOT/'detailed_results/component_mapping.json').read_text())}
    choices=json.loads((ROOT/'component_selection_results/locked_selection.json').read_text())['methods']
    for row in rows:
        row['method']=choices.get(str(row['line']),'incumbent')
        # BEA's revised portfolio price construction and unsupported composites
        # have explicit historical treatment, never a guessed source mixture.
        if row['mapping_type']!='direct' or row['line']==268 or row['line'] in PUBLIC_SOURCE_GAPS:
            row['source_id']=None
        if row['method']!='incumbent':
            row['source_id']=None
        row['seasonal_status']='SA' if str(row['source_id']).startswith(('CUSR','WPS')) else 'NSA'
        row['source_options']=[row['source_id']] if row['source_id'] else []
        if row['source_id'] and row['source_id'].startswith('CUSR'):
            alternative='CUUR'+row['source_id'][4:]
            legacy=legacy_rows[row['line']]
            if alternative in legacy['candidate_sources']:
                row['source_options'].append(alternative)
        row['treatment']=('Audited source with retained ridge bridge; source coefficient requires 48 training observations; otherwise the explicitly retained historical ridge features are used.'
            if row['source_id'] else 'Historical component method; no target-month BEA outcome or undocumented composite weights.')
        if row['line'] in PUBLIC_SOURCE_GAPS:row['treatment']+=' '+PUBLIC_SOURCE_GAPS[row['line']]
    return rows


def model_hash():
    paths=[ROOT/name for name in ['live_contract.py','live_forecast.py','backtest.py','exact_pce.py','revised_pce.py','detailed_flash.py','component_select.py',
        'live_bea_contract.json','detailed_results/component_mapping.json','mapping_audit_results/mapping.json','component_selection_results/locked_selection.json']]
    return hashlib.sha256(b''.join(path.read_bytes() for path in paths)).hexdigest()


def source_ids():
    return sorted({sid for r in production_contract() for sid in r['source_options']})
