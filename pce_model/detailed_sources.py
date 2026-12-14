"""Resolve BEA source descriptions against official FRED metadata, then cache inputs."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import difflib
import hashlib
import json
import re
import time
import pandas as pd
from openpyxl import load_workbook
from collect import session, fred, CACHE, ROOT


def normalize(s):
    return re.sub(r'[^a-z0-9]+',' ',str(s).lower()).strip()


def source_rows():
    workbook=load_workbook(CACHE/'bea_source_mapping.xlsx',read_only=True,data_only=True)
    rows=[]
    for row in workbook.active.rows:
        if not isinstance(row[0].value,(int,float)):
            continue
        line=int(row[0].value)
        if line>356:
            continue
        name=str(row[1].value or '')
        leading=len(name)-len(name.lstrip())
        rows.append(dict(line=line,name=name.strip(),source=str(row[3].value or '').strip(),
            seasonal=str(row[4].value or '').strip(),
            depth=int(row[1].alignment.indent or 0)+leading//4))
    return rows


# Deliberate nomenclature aliases, reviewed against BLS catalog item names.
ALIASES={68:'SEMC03',110:'SERE02',119:'SEHE02',135:'SERE02',139:'SEGB02',
    144:'SS33032',167:'SEHG01',216:'SS62032',251:'SEHB01',283:'SEED04',284:'SEED04',
    295:'SEEB02',297:'SEEB04',301:'SS68023',310:'SEGD04',312:'SEGD03',313:'SEGD04',
    314:'SEGD04',329:'SEHP03'}

# Source descriptions that cannot be decomposed safely into independent positive
# spending categories are retained as opaque aggregates, not silently dropped.
OPAQUE={156,163,272,275,279,285,328,334,338,342}
PPI={111:'WPU0381',174:'PCU621111621111',177:'PCU621610621610',178:'WPU511102',
    184:'PCU622110622110',185:'PCU622110622110',186:'PCU622110622110',
    188:'PCU623110623110',189:'PCU623110623110',207:'PCU4811114811111',
    262:'PCU523120523120101',263:'PCU523120523120102',265:'PCU523110523110201',
    266:'PCU523110523110202',267:'PCU5231205231204',268:'WPU402',
    272:'PCU5241265241262',299:'WPU451101',302:'WPU461101',305:'WPU451101'}


def partition(rows=None):
    rows=source_rows() if rows is None else rows
    # The published workbook resets indentation at Services and gives NPISH an
    # extra indent. Restore the accounting hierarchy explicitly at those roots.
    rows=[dict(r,depth=(r['depth']+1 if 150<=r['line']<342 else r['depth'])) for r in rows]
    tree={r['line']:dict(r,children=[]) for r in rows}
    stack=[]
    for r in rows:
        while stack and tree[stack[-1]]['depth']>=r['depth']:
            stack.pop()
        if stack:
            tree[stack[-1]]['children'].append(r['line'])
        stack.append(r['line'])
    selected=[]
    def visit(line,sign=1):
        r=tree[line]
        if r['name'].startswith('Less:'):sign=-sign
        if line in OPAQUE or r['source'] or not r['children']:
            selected.append(dict(r,sign=sign))
        else:
            for child in r['children']:visit(child,sign)
    visit(1)
    return selected


def build_detailed_mapping():
    items=json.loads((CACHE/'bls_cpi_items.json').read_text())
    names={normalize(r['item_name']):r for r in items}
    codes={r['item_code']:r for r in items}
    reference=json.loads((CACHE/'bls_cpi_series_reference.json').read_text())
    existing={r['series_id'] for r in reference}
    result=[]
    for r in partition():
        line=r['line']; item=None; kind='univariate'; source_id=None
        src=r['source']
        if src.startswith('CPI '):
            item=names.get(normalize(src[4:]))
            if line in ALIASES:item=codes.get(ALIASES[line])
        if line==156:item=codes['SEHA']
        if item:
            desired='CUUR0000' if r['seasonal'].startswith('NSA') else 'CUSR0000'
            candidate=desired+item['item_code']
            if candidate not in existing:candidate='CUUR0000'+item['item_code']
            source_id=candidate;kind='CPI'
        elif line in PPI:
            source_id=PPI[line];kind='PPI'
        noncore=(73<=line<=103 or 113<=line<=119 or line in [170,171])
        result.append(dict(**{k:v for k,v in r.items() if k!='children'},
            kind=kind,source_id=source_id,bls_item=item['item_name'] if item else None,
            excluded_from_core=noncore,
            proxy=(line in {156,178,184,185,186,299,305}),
            historical_source_change=(line in {268,299,305})))
    (CACHE/'detailed_component_mapping.json').write_text(json.dumps(result,indent=2))
    return result


def download_bls(ids):
    ids=sorted(s for s in ids if not (CACHE/f'BLS_{s}.csv').exists())
    if not ids:return
    key=None
    for f in [ROOT.parent/'.env.local',ROOT.parent/'.env']:
        m=re.search(r'^BLS_API_KEY\s*=\s*(.+)',f.read_text(),re.M)
        if m:key=m.group(1).strip().strip('\"\'');break
    for pos in range(0,len(ids),50):
        batch=ids[pos:pos+50]
        response=session().post('https://api.bls.gov/publicAPI/v2/timeseries/data/',json={
            'seriesid':batch,'startyear':'2007','endyear':'2026','catalog':True,'registrationkey':key},timeout=60)
        if response.status_code!=200:raise RuntimeError(f'BLS HTTP {response.status_code}')
        payload=response.json()
        if payload.get('status')!='REQUEST_SUCCEEDED':
            raise RuntimeError('BLS bulk request failed; request details withheld')
        # Save only results and public messages, not credential-bearing requests.
        tag=hashlib.sha256(';'.join(batch).encode()).hexdigest()[:12]
        (CACHE/f'bls_detailed_batch_{tag}.json').write_text(json.dumps({
            'fetched_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
            'message':payload.get('message',[]),'Results':payload.get('Results',{})}))
        for series in payload.get('Results',{}).get('series',[]):
            rows=[]
            for d in series.get('data',[]):
                if d['period'] in [f'M{n:02}' for n in range(1,13)]:
                    value=pd.to_numeric(d['value'],errors='coerce')
                    if pd.notna(value):
                        rows.append(dict(date=f"{d['year']}-{d['period'][1:]}-01",value=float(value)))
            if rows:
                pd.DataFrame(rows).sort_values('date').to_csv(CACHE/f"BLS_{series['seriesID']}.csv",index=False)
                (CACHE/f"BLS_{series['seriesID']}.meta.json").write_text(json.dumps(series.get('catalog',{}),indent=2))
        print('Downloaded BLS batch',pos//50+1,'of',(len(ids)+49)//50,flush=True)


def collect_detailed():
    mapping=build_detailed_mapping()
    ids=set(r['source_id'] for r in mapping if r['kind']=='CPI')
    # If an SA source is not published for a month, NSA is an explicit fallback.
    ids|={s.replace('CUSR','CUUR',1) for s in ids if s.startswith('CUSR')}
    download_bls(ids)
    ppi=set(r['source_id'] for r in mapping if r['kind']=='PPI')
    with ThreadPoolExecutor(max_workers=5) as pool:
        for value in pool.map(fred,sorted(ppi)):print(value,flush=True)
    key=None
    for f in [ROOT.parent/'.env.local',ROOT.parent/'.env']:
        match=re.search(r'^FRED_API_KEY\s*=\s*(.+)',f.read_text(),re.M)
        if match:key=match.group(1).strip().strip('\"\'');break
    for sid in sorted(ppi):
        path=CACHE/f'{sid}.meta.json'
        if path.exists():continue
        response=session().get('https://api.stlouisfed.org/fred/series',params={
            'api_key':key,'file_type':'json','series_id':sid},timeout=25)
        if response.status_code!=200:raise RuntimeError(f'Cannot validate PPI metadata: {sid}')
        records=response.json().get('seriess',[])
        if len(records)!=1:raise RuntimeError(f'Unexpected PPI metadata: {sid}')
        path.write_text(json.dumps(records[0],indent=2))
    print('Partition',len(mapping),'CPI',sum(r['kind']=='CPI' for r in mapping),
        'PPI',sum(r['kind']=='PPI' for r in mapping),'univariate',sum(r['kind']=='univariate' for r in mapping))


def catalog():
    path=CACHE/'fred_ppi_catalog.json'
    if path.exists():
        return json.loads(path.read_text())
    key=None
    for f in [ROOT.parent/'.env.local',ROOT.parent/'.env']:
        m=re.search(r'^FRED_API_KEY\s*=\s*(.+)',f.read_text(),re.M)
        if m:
            key=m.group(1).strip().strip('\"\'');break
    records={}
    terms=['Health Care Services','Investment Services','Insurance','Employment Placement',
           'Air Transportation','Medical Laboratories','Commercial Banking','Legal Services','Apparel']
    for term in terms:
        r=session().get('https://api.stlouisfed.org/fred/series/search',params={
            'api_key':key,'file_type':'json','search_text':'Producer Price Index '+term,
            'limit':1000,'filter_variable':'frequency','filter_value':'Monthly'},timeout=35)
        if r.status_code!=200:
            raise RuntimeError(f'FRED metadata search failed: {term}, status {r.status_code}')
        for row in r.json().get('seriess',[]):
            records[row['id']]=row
        time.sleep(.15)
    path.write_text(json.dumps(list(records.values())))
    return list(records.values())


def main():
    rows=source_rows()
    (CACHE/'bea_mapping_hierarchy.json').write_text(json.dumps(rows,indent=2))
    cpi=json.loads((CACHE/'fred_cpi_catalog.json').read_text())
    by_name={}
    for row in cpi:
        title=row['title']
        if not title.startswith('Consumer Price Index for All Urban Consumers: ') or ' in U.S. City Average' not in title:
            continue
        name=title.split(': ',1)[1].split(' in U.S. City Average')[0]
        by_name.setdefault(normalize(name),[]).append(row)
    matches=[]
    for row in rows:
        src=row['source']
        if not src.startswith('CPI '):
            continue
        name=src[4:].strip()
        candidates=by_name.get(normalize(name),[])
        close=difflib.get_close_matches(normalize(name),list(by_name),n=1,cutoff=.5)
        matches.append(dict(**row,exact_name=bool(candidates),
            match_name=normalize(name) if candidates else (close[0] if close else ''),
            candidates=[dict(id=r['id'],title=r['title'],seasonal=r['seasonal_adjustment'],
                start=r['observation_start'],end=r['observation_end']) for r in candidates],
            suggested=[dict(id=r['id'],title=r['title'],seasonal=r['seasonal_adjustment'])
                       for r in by_name.get(close[0],[])][:4] if close and not candidates else []))
    (CACHE/'cpi_mapping_candidates.json').write_text(json.dumps(matches,indent=2))
    print('CPI exact name matches',sum(r['exact_name'] for r in matches),'of',len(matches),flush=True)
    for r in matches:
        if not r['exact_name']:
            print('UNMATCHED',r['line'],r['source'],'=>',[(v['id'],v['title']) for v in r['suggested']],flush=True)
    ppi=catalog()
    print('PPI catalog',len(ppi),'series',flush=True)


if __name__=='__main__':
    import sys
    if '--collect' in sys.argv:collect_detailed()
    else:main()
