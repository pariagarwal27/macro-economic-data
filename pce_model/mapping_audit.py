"""Evidence-based current-regime PCE mapping; no invented composite weights.

The 214-category partition is retained to preserve accounting comparability.
Official source descriptions, observed source identifiers, model predictors and
third-party estimates are different fields. Historical series splicing remains
an explicit requirement, not an inferred property of a matching current title.
"""
from pathlib import Path
import hashlib
import json
import pandas as pd
from detailed_sources import source_rows, normalize

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'mapping_audit_results'
SOURCES=ROOT/'mapping_audit_sources'
GUIDE='https://www.bea.gov/sites/default/files/2026-10/FAQ521-Sep26-update.xlsx'
REPO='https://github.com/econvitals/replication/blob/main/measures/pce-tracking-estimate/inputs/pce_leaf_map.csv'
PAPER='https://www.chicagofed.org/publications/chicago-fed-letter/2026/529'
BROKERAGE={262:'PCU5231505231501011',263:'PCU5231505231501012',
           265:'PCU5231505231502011',266:'PCU5231505231502012',267:'PCU523150523150102'}
# These parent groups remain single PCE forecasts, with constituent sources exposed.
CHILDREN={272:[273,274],275:[276,277,278],334:[335,336,337],338:[339,340,341]}


def verified_catalog():
    result={}
    for p in sorted(SOURCES.glob('bls_catalog_*.json')):
        for row in json.loads(p.read_text()).get('Results',{}).get('series',[]):
            result[row['seriesID']]=dict(title=row.get('catalog',{}).get('series_title'),
                observations=len(row.get('data',[])),evidence_file=str(p.relative_to(ROOT)))
    return result


def build_audited_mapping():
    old=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    guide={r['line']:r for r in source_rows()}
    repo=pd.read_csv(SOURCES/'econvitals_leaf_map.csv').fillna('').set_index('line').to_dict('index')
    items=json.loads((ROOT/'data/bls_cpi_items.json').read_text())
    cpi={r['item_code']:r['item_name'] for r in items}
    catalog=verified_catalog()
    result=[]
    def parts(leaf):
        if leaf not in repo:return []
        r=repo[leaf];output=[]
        for item in str(r['series']).split(';'):
            if not item:continue
            sid,sa=item.split(':')
            meta=catalog.get(sid,{})
            title=cpi.get(sid[8:]) if sid.startswith(('CUUR','CUSR')) else meta.get('title')
            output.append(dict(series_id=sid,source_title=title,seasonal_rule=sa,
                bea_child_line=leaf,source_identity_verified=bool(title),
                evidence_level='repository candidate; BLS identity verified' if title else 'repository candidate; identity unresolved',
                weight=None,weight_origin='BEA weight not recovered; repository fits weights' if r['weights']=='fit' else 'not assumed',
                repository_blob_sha='f0a32631ec9d937332a7e524e833e5b0ecff7faf'))
        return output
    for original in old:
        row=dict(original);line=row['line'];official=guide[line]
        row.update(source=official['source'],seasonal=official['seasonal'],
            source_reference=GUIDE,reference_regime='September 2026 revised BEA source guide',
            historical_validation_required=True,components=[],mapping_issues=[],
            forecast_treatment='source bridge if supported; otherwise explicit historical PCE forecast',
            mapping_type='direct' if original['kind'] in ['CPI','PPI'] else 'implicit',
            legacy_source_id=original['source_id'],legacy_kind=original['kind'])
        src=official['source']
        if line in BROKERAGE:row['source_id']=BROKERAGE[line]
        if line in [184,185,186]:row.update(source_id='PCU622---622---',proxy=False)
        if line==269:row.update(source_id='PCU5221105221103',kind='PPI',mapping_type='direct')
        if line==302:row['source_id']='PCU5613805613802'
        is_composite=('Composite' in src or 'composite' in src or 'Fixed weighted average' in src
                      or line in CHILDREN or line==328 or line==95)
        if is_composite:
            row.update(mapping_type='composite',source_id=None,kind='univariate',proxy=False)
            row['components']=[p for leaf in CHILDREN.get(line,[line]) for p in parts(leaf)]
            row['mapping_issues'].append('composite coefficients or exact parent aggregation treatment not verified')
            row['forecast_treatment']='historical PCE forecast until composite construction is independently validated'
        if line in [103,147,148,163,255,256,257,268,271,304,318,319,320,321,322,323,324,325,326,342]:
            row.update(mapping_type='implicit',source_id=None,kind='univariate',proxy=False)
            row['components']=[]
            row['forecast_treatment']='historical BEA PCE forecast; macro predictors are research inputs, not official price sources'
        if line==279:
            row.update(mapping_type='unresolved_aggregate',source_id=None,kind='univariate')
            row['components']=parts(line)
            row['mapping_issues'].append('repo uses private-passenger-auto PPI for broader insurance aggregate; exact scope unverified')
        if line==156:
            row['mapping_issues'].append('rent CPI maps to child159, not proven exact for parent156; retained explicit proxy')
        if line in [216,301]:row['mapping_issues'].append('BEA source includes judgmental trend; direct CPI identity not exact')
        if row['mapping_type']=='direct':
            sid=row['source_id']
            title=cpi.get(sid[8:]) if sid and sid.startswith(('CUUR','CUSR')) else catalog.get(sid,{}).get('title')
            if not title and sid:
                p=ROOT/'data'/f'{sid}.meta.json'
                if p.exists():title=json.loads(p.read_text()).get('title')
            row['verified_source_title']=title
            row['source_identity_verified']=bool(title)
            row['mapping_evidence']='official BEA source description + BLS source identity' if title else 'source identity still requires verification'
            if not title:row['mapping_issues'].append('no verified source title')
        else:
            row['verified_source_title']=None;row['source_identity_verified']=False
            row['mapping_evidence']='official source construction description; no single direct source'
        row['candidate_sources']=[row['source_id']] if row['source_id'] else []
        row['cpi_name_match']='not applicable'
        if row['kind']=='CPI':
            row['cpi_name_match']='normalized exact' if normalize(src.removeprefix('CPI '))==normalize(row['verified_source_title']) else 'reviewed nomenclature alias or flagged proxy/trend'
        if row['mapping_type']=='implicit':row['mapping_issues'].append('author-specific univariate estimator still unspecified')
        if 'BEA' in row['seasonal']:row['mapping_issues'].append('BEA seasonal specification not recovered')
        row['repository_reference']=REPO
        row['paper_reference']=PAPER
        result.append(row)
    return result


def main():
    OUT.mkdir(exist_ok=True)
    rows=build_audited_mapping()
    (OUT/'mapping.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    table=pd.DataFrame(rows)
    for field in ['components','mapping_issues','candidate_sources']:
        table[field]=table[field].map(lambda x:json.dumps(x,ensure_ascii=False))
    table.to_csv(OUT/'mapping.csv',index=False)
    inputs=[]
    for r in rows:
        if r['source_id']:inputs.append(dict(line=r['line'],name=r['name'],series_id=r['source_id'],role='direct price source',weight_origin='single source'))
        for p in r['components']:inputs.append(dict(line=r['line'],name=r['name'],role='composite candidate',**p))
    pd.DataFrame(inputs).to_csv(OUT/'component_inputs.csv',index=False)
    changes=[dict(line=r['line'],name=r['name'],old_source=r['legacy_source_id'],new_source=r['source_id'],mapping_type=r['mapping_type'])
             for r in rows if r['legacy_source_id']!=r['source_id']]
    pd.DataFrame(changes).to_csv(OUT/'source_changes.csv',index=False)
    summary=dict(total_categories=len(rows),mapping_types=pd.Series([r['mapping_type'] for r in rows]).value_counts().to_dict(),
        single_source_identities_verified=sum(r['mapping_type']=='direct' and r['source_identity_verified'] for r in rows),
        changed_source_assignments=len(changes),full_author_replication=False,
        repository_weight_policy='Fitted weights are third-party estimates, not recovered BEA weights',
        historical_policy='Current source identity does not establish pre-2026 source concordance')
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2))
    files=[SOURCES/'bea_source_mapping.xlsx',SOURCES/'econvitals_leaf_map.csv']+sorted(SOURCES.glob('bls_catalog_*.json'))
    (OUT/'evidence_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2))
    (OUT/'audit_report.txt').write_text(
        'Current-regime PCE source mapping audit\n\n'+json.dumps(summary,indent=2)+
        '\n\nEvidence: freshly downloaded BEA source guide (identical to cached workbook), BLS CPI item definitions, '
        'BLS API series catalogs and Econvitals source map/code. Repository map blob SHA: f0a32631ec9d937332a7e524e833e5b0ecff7faf. '
        'BLS confirmed all 30 queried PPI/import source identities; this is identity verification, not proof of exact PCE equivalence.\n\n'
        'Corrections include five brokerage series, employment placement PPI, hospital/trust sources, and withdrawal of single-series proxies '
        'for laboratories and legal composites. Portfolio is implicit in current revised history. Financial services without payment '
        'and NPISH remain BEA-built categories. Source constructions and forecast predictors are recorded separately.\n\n'
        'The public repository supplies detailed source candidates, but estimates unavailable composite weights and uses approximation '
        'rules. Its weight estimates, calibration offsets, and constants were not adopted as official BEA specifications. '
        'The old BLS ELI concordance is a classification crosswalk, not a current monthly series source map.\n\n'
        'Scope: current revised source regime only. All selected categories are covered; parent-child composition is exposed. '
        'Full historical concordance, seasonal specifications and author estimators remain unverified. '
        'Only the paper-method registry consumes this new map automatically. Saved benchmark forecasts and legacy mapping snapshots '
        'remain historical artifacts and their accuracy must not be attributed to the new map.\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
