"""Cache official public data for the research backtest. Never cache API keys."""
from pathlib import Path
import concurrent.futures as cf
import hashlib
import json
import re
import requests
import time

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'data'
CACHE.mkdir(exist_ok=True)


def session():
    s = requests.Session()
    s.trust_env = False  # This workspace's shell proxy is an unavailable localhost endpoint.
    return s


def bea(table):
    path = CACHE / f'{table}.json'
    if path.exists():
        return table, 'cached'
    key = None
    for f in [ROOT.parent / '.env.local', ROOT.parent / '.env']:
        if not f.exists():
            continue
        match = re.search(r'^BEA_API_KEY\s*=\s*(.+)', f.read_text(), re.M)
        if match:
            key = match.group(1).strip().strip('\"\'')
            break
    if not key:
        raise RuntimeError('Configured BEA API key is required')
    params = dict(UserID=key, method='GetData', DataSetName='NIUnderlyingDetail',
                  TableName=table, Frequency='M', Year='ALL', ResultFormat='JSON')
    response = session().get('https://apps.bea.gov/api/data', params=params, timeout=90)
    # Do not include the request URL (contains credentials) in exceptions or saved JSON.
    if response.status_code != 200:
        raise RuntimeError(f'BEA {table} HTTP {response.status_code}')
    result = response.json()['BEAAPI']['Results']
    if not result.get('Data'):
        raise RuntimeError(f'BEA {table} returned no rows')
    path.write_text(json.dumps(result), encoding='utf-8')
    return table, len(result['Data'])


SERIES = [
    'PCEPI', 'PCEPILFE', 'CPIAUCSL', 'CPILFESL', 'CUSR0000SAF11',
    'CUSR0000SEFV', 'CUSR0000SAA', 'CUSR0000SETA01', 'CUSR0000SETA02',
    'CUSR0000SAH3', 'CUSR0000SARC', 'CUSR0000SAGC', 'CUSR0000SAM1',
    'CUSR0000SAEC', 'CUSR0000SEHA', 'CUSR0000SEHC', 'CUSR0000SEHB',
    'CUSR0000SEHF01', 'CUSR0000SEHF02', 'CUSR0000SEHG', 'CUSR0000SETB01',
    'CUSR0000SAS4', 'CUSR0000SARS', 'CUSR0000SAES', 'CUSR0000SAS367',
    'CUSR0000SAM2', 'PCU622110622110', 'WPU511101', 'PCU621610621610',
    'PCU6231106231101', 'PCU481111481111', 'WPU401', 'WPU402',
    'WPSFD4', 'WPSFD49116', 'WPSFD42',
    'CPIAPPSL', 'CUSR0000SEMD', 'CUSR0000SETD', 'CUSR0000SASL2RS',
    'CUSR0000SAF116', 'CUSR0000SEHF', 'CUSR0000SEEE01',
]


def fred(series):
    path = CACHE / f'{series}.csv'
    if path.exists():
        return series, 'cached'
    url = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
    response = session().get(url, params={'id': series}, timeout=45)
    if response.status_code != 200 or not response.text.startswith('observation_date,'):
        return series, f'unavailable HTTP {response.status_code}'
    path.write_bytes(response.content)
    return series, len(response.content)


def mapping():
    path = CACHE / 'bea_source_mapping.xlsx'
    if path.exists():
        return 'mapping', 'cached'
    url = 'https://www.bea.gov/sites/default/files/2026-10/FAQ521-Sep26-update.xlsx'
    response = session().get(url, timeout=40)
    if response.status_code != 200 or not response.content.startswith(b'PK'):
        return 'mapping', 'unavailable'
    path.write_bytes(response.content)
    return 'mapping', len(response.content)


if __name__ == '__main__':
    jobs = [(bea, t) for t in ['U20404', 'U20405']]
    jobs += [(fred, s) for s in SERIES]
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(fn, arg) for fn, arg in jobs]
        futures.append(pool.submit(mapping))
        for f in cf.as_completed(futures):
            try:
                print(f.result(), flush=True)
            except Exception as exc:
                print(type(exc).__name__, 'download failed; request details withheld', flush=True)
    manifest = {
        'retrieved_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'bea': 'https://apps.bea.gov/api/data (NIUnderlyingDetail, monthly, all years)',
        'fred': 'https://fred.stlouisfed.org/graph/fredgraph.csv',
        'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in CACHE.iterdir() if p.name != 'manifest.json'},
        'vintages': 'Latest revised official history, not historical release vintages',
    }
    (CACHE / 'manifest.json').write_text(json.dumps(manifest, indent=2))
