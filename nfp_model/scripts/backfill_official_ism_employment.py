"""Archive publisher-issued ISM employment tables and build an as-published panel.

No November 2026 report or outcome is used. Historical captures are retrospective,
never represented as captures made before release. Conflicting DB values survive.
"""
import argparse, calendar, hashlib, json, re, sqlite3, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
import pandas as pd
import requests
from bs4 import BeautifulSoup
from rebuild_nfp_direction import origin_cutoff

ROOT=Path(__file__).resolve().parents[2]
BASE='https://www.prnewswire.com'
MONTHS={m.lower():i for i,m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower():i for i,m in enumerate(calendar.month_abbr) if m})

def month_in(text):
 match=re.search(r'\b('+'|'.join(MONTHS)+r')\s+(20\d{2})\b',text,re.I)
 if not match:raise ValueError('Explicit report reference month missing')
 return f'{match[2]}-{MONTHS[match[1].lower()]:02}'

def parse_report(html,url):
 if urlparse(url).hostname!='www.prnewswire.com' or not urlparse(url).path.startswith('/news-releases/'):
  raise ValueError('Not the publisher newswire')
 soup=BeautifulSoup(html,'html.parser');text=soup.get_text(' ',strip=True)
 heading=soup.find('h1');title=heading.get_text(' ',strip=True) if heading else ''
 if not re.search(r'News provided by\s+Institute for Supply Management',text,re.I):
  raise ValueError('Publisher identity missing')
 if re.search(r'non.manufacturing|services|\bNMI\b',title,re.I):kind='services'
 elif re.search(r'manufacturing',title,re.I):kind='manufacturing'
 else:raise ValueError('Not an ISM services/manufacturing report')
 dates=[m.get('content','') for m in soup.select('meta') if m.get('name','').lower() in ('date','pubdate','datepublished') or m.get('property')=='article:published_time']
 dates=[d for d in dates if re.match(r'20\d\d-\d\d-\d\dT',d)]
 if not dates:raise ValueError('Publication timestamp missing')
 published=pd.Timestamp(dates[0])
 if published.tzinfo is None:raise ValueError('Publication timezone missing')
 try:reference=month_in(title)
 except ValueError:
  # Older ISM titles omit the year. The report month must still be explicit
  # and match the month preceding the original publication timestamp.
  reference=str(published.tz_localize(None).to_period('M')-1)
  if not re.search(r'\b'+calendar.month_name[int(reference[5:])]+r'\b',title,re.I):raise ValueError('Report month cannot be resolved')
 if reference>='2026-11':raise ValueError('November and later excluded')
 rows=[]
 for table in soup.select('table'):
  cells=[[c.get_text(' ',strip=True) for c in tr.select('th,td')] for tr in table.select('tr')]
  if not cells or not cells[0] or cells[0][0].lower()!='employment' or cells[0][-1].lower()!='index':continue
  for row in cells[1:]:
   if len(row) not in (5,6):continue
   try:month=month_in(row[0]);value=float(row[-1].strip('% '))
   except ValueError:continue
   if not 0<=value<=100 or month>reference:raise ValueError('Invalid employment table')
   rows.append(dict(reference_month=month,value=value))
 if len({r['reference_month'] for r in rows})!=len(rows) or not any(r['reference_month']==reference for r in rows):
  raise ValueError('No unambiguous current employment table')
 return dict(kind=kind,reference_month=reference,published_at=published.tz_convert('UTC').isoformat(),
             source_url=url,title=title,readings=rows)

def eligible_employment(reports,kind,target,cutoff):
 # Latest two distinct months from eligible publication vintages; never use a
 # revision published after this origin or invent unavailable current-month data.
 eligible=[r for r in reports if r['kind']==kind and pd.Timestamp(r['published_at'])<=pd.Timestamp(cutoff)]
 bymonth={}
 for report in sorted(eligible,key=lambda r:r['published_at']):
  for row in report['readings']:
   if row['reference_month']<=target:bymonth[row['reference_month']]={**row,'published_at':report['published_at'],'source_url':report['source_url'],'sha256':report.get('sha256')}
 months=sorted(bymonth,reverse=True)
 if not months or pd.Period(target,'M').ordinal-pd.Period(months[0],'M').ordinal>1:return None
 latest=bymonth[months[0]]
 previous=bymonth.get(str(pd.Period(months[0],'M')-1))
 return latest,previous

def parse_annual_revision(html,url):
 soup=BeautifulSoup(html,'html.parser');title=soup.h1.get_text(' ',strip=True)
 text=soup.get_text(' ',strip=True)
 if not re.search('annual adjustments to seasonal',title,re.I) or not re.search(r'News provided by\s+Institute for Supply Management',text,re.I):return []
 if urlparse(url).hostname!='www.prnewswire.com':raise ValueError('Wrong annual revision publisher')
 meta=soup.find('meta',attrs={'name':'date'})
 if not meta:raise ValueError('Missing annual publication')
 published=pd.Timestamp(meta['content'])
 if published.tzinfo is None:raise ValueError('Missing annual timezone')
 reports=[]
 for table in soup.select('table'):
  cells=[[c.get_text(' ',strip=True) for c in tr.select('th,td')] for tr in table.select('tr')]
  if not cells or not cells[0] or not re.search(r'Revised.*Seasonally Adjusted Indexes',cells[0][0],re.I):continue
  label=cells[0][0];kind='services' if re.search(r'Non.Manufacturing|Services',label,re.I) else 'manufacturing'
  headers=[r for r in cells if 'Employment' in r]
  if not headers:continue
  col=headers[0].index('Employment');rows=[]
  for row in cells:
   if len(row)<=col or row[0].lower() not in MONTHS or not re.fullmatch(r'20\d{2}',row[1]):continue
   reference=f'{row[1]}-{MONTHS[row[0].lower()]:02}';value=float(row[col])
   if not 10<=value<=90:raise ValueError('Annual index extraction outside sanity bounds')
   rows.append(dict(reference_month=reference,value=value))
  if rows:
   reports.append(dict(kind=kind,reference_month=max(r['reference_month'] for r in rows),
    published_at=published.tz_convert('UTC').isoformat(),source_url=url,title=title,readings=rows,is_revision_only=True))
 return reports

def fetch(url,cache):
 file=cache/(hashlib.sha256(url.encode()).hexdigest()+'.html')
 if not file.exists():
  for attempt in range(4):
   response=requests.get(url,timeout=40,headers={'User-Agent':'MacroEconomicDashboard historical research/1.0'})
   if response.status_code!=429:break
   time.sleep(min(20,3*(attempt+1)))
  response.raise_for_status();file.write_bytes(response.content)
  time.sleep(.35)
 return file.read_bytes()

def discover(cache):
 urls=set();pages=[]
 for page in range(1,13):
  url=f'{BASE}/news/institute-for-supply-management/?page={page}&pagesize=100'
  raw=fetch(url,cache);soup=BeautifulSoup(raw,'html.parser');found=[]
  for a in soup.select('a[href]'):
   href=a['href'];title=a.get_text(' ',strip=True)
   if '/news-releases/' not in href:continue
   if not re.search(r'\b(?:PMI|NMI)\b|Report On Business',title,re.I) or re.search(r'hospital',title,re.I):continue
   try:month=month_in(title)
   except ValueError:
    date=re.match(r'([A-Za-z]{3})\s+(\d{1,2}),\s+(\d{4})',title)
    if not date:continue
    month=str(pd.Period(f'{date[3]}-{MONTHS[date[1].lower()]:02}','M')-1)
   if re.search(r'services|non.manufacturing|\bNMI\b|manufacturing',title,re.I) and '2010-01'<=month<'2026-11':found.append(urljoin(BASE,href))
  urls.update(found);pages.append(dict(url=url,sha256=hashlib.sha256(raw).hexdigest(),matching=len(found)))
  print(f'listing {page}: {len(found)} matching reports',flush=True)
  # Each page covers roughly 2 years, stop after 2010 is passed.
  if page>=9 and not found:break
 return sorted(urls),pages

def store(reports,database,out):
 now=datetime.now(timezone.utc).isoformat();conflicts=[];counts=dict(vintagesAdded=0,releasesAdded=0,firstReleaseFilled=0,revision1Filled=0,latestRevisionFilled=0)
 with sqlite3.connect(database,timeout=30) as db:
  backup=out/'database-before-ism-backfill.db'
  if not backup.exists():
   with sqlite3.connect(backup) as dest:db.backup(dest)
  columns=['first_release_value','first_release_at','revision_1_value','revision_1_at','final_revision_value','revised_released_at']
  query='SELECT metric_id,reference_period,'+','.join(columns)+" FROM metric_period_values WHERE metric_id IN ('us-ism-manufacturing-employment','us-ism-services-employment')"
  with sqlite3.connect(backup) as original:
   original_cells={r[:2]:r[2:] for r in original.execute(query)}
  db.execute('''CREATE TABLE IF NOT EXISTS ism_official_employment_vintages (
   kind TEXT NOT NULL,reference_month TEXT NOT NULL,published_at TEXT NOT NULL,value REAL NOT NULL,
   source_url TEXT NOT NULL,source_sha256 TEXT NOT NULL,captured_at TEXT NOT NULL,
   is_current_month INTEGER NOT NULL,PRIMARY KEY(kind,reference_month,published_at,source_sha256))''')
  for report in reports:
   metric='us-ism-'+report['kind']+'-employment'
   if not db.execute('SELECT 1 FROM metrics WHERE id=?',(metric,)).fetchone():raise ValueError('Missing metric '+metric)
   for row in report['readings']:
    reference=row['reference_month'];period=reference+'-01';value=row['value'];published=report['published_at']
    before=db.total_changes
    iscurrent=reference==report['reference_month'] and not report.get('is_revision_only',False)
    db.execute('INSERT OR IGNORE INTO ism_official_employment_vintages VALUES (?,?,?,?,?,?,?,?)',(report['kind'],reference,published,value,report['source_url'],report['sha256'],now,int(iscurrent)))
    counts['vintagesAdded']+=db.total_changes-before
    # Original release and published changed historical values belong in release
    # history; unchanged restatements stay in the complete vintage ledger above.
    previous=db.execute('SELECT value FROM releases WHERE metric_id=? AND period_date=? AND julianday(released_at)<julianday(?) ORDER BY julianday(released_at) DESC LIMIT 1',(metric,period,published)).fetchone()
    if iscurrent or previous and previous[0]!=value:
     existing=db.execute('SELECT value FROM releases WHERE metric_id=? AND period_date=? AND julianday(released_at)=julianday(?)',(metric,period,published)).fetchone()
     if existing and existing[0]!=value:conflicts.append(dict(metric=metric,period=period,column='releases',existing=existing[0],official=value,source=report['source_url']))
     elif not existing:
      before=db.total_changes
      db.execute('INSERT OR IGNORE INTO releases(metric_id,period_date,released_at,value,supporting_doc_url,notes) VALUES (?,?,?,?,?,?)',(metric,period,published,value,report['source_url'],f'Official ISM-issued PR Newswire employment table; source_sha256={report["sha256"]}; retrospectively captured {now}; '+('original release' if iscurrent else 'historical seasonal revision')))
      counts['releasesAdded']+=int(db.total_changes>before)
    db.execute('INSERT OR IGNORE INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(metric,period))
    if iscurrent:
     current=db.execute('SELECT first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',(metric,period)).fetchone()[0]
     if current is None:
      db.execute('UPDATE metric_period_values SET first_release_value=?,first_release_at=? WHERE metric_id=? AND reference_period=?',(value,published,metric,period));counts['firstReleaseFilled']+=1
     elif current!=value:conflicts.append(dict(metric=metric,period=period,column='first_release_value',existing=current,official=value,source=report['source_url']))
  # A revision is an actual changed value, not a repeated unchanged table row.
  for kind,reference in db.execute('SELECT DISTINCT kind,reference_month FROM ism_official_employment_vintages').fetchall():
   metric='us-ism-'+kind+'-employment';period=reference+'-01'
   values=db.execute('SELECT value,published_at,is_current_month FROM ism_official_employment_vintages WHERE kind=? AND reference_month=? ORDER BY julianday(published_at)',(kind,reference)).fetchall()
   originals=[v for v in values if v[2]]
   if not originals:continue
   original=originals[0];last=original[0];changes=[]
   for value,published,_ in values:
    if pd.Timestamp(published)<=pd.Timestamp(original[1]):continue
    if value!=last:changes.append((value,published));last=value
   if changes:
    cur=db.execute('SELECT revision_1_value,final_revision_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',(metric,period)).fetchone()
    for col,datecol,item,current in [('revision_1_value','revision_1_at',changes[0],cur[0]),('final_revision_value','revised_released_at',changes[-1],cur[1])]:
     if current is None:
      db.execute(f'UPDATE metric_period_values SET {col}=?,{datecol}=? WHERE metric_id=? AND reference_period=?',(*item,metric,period));counts['revision1Filled' if col=='revision_1_value' else 'latestRevisionFilled']+=1
     elif current!=item[0]:conflicts.append(dict(metric=metric,period=period,column=col,existing=current,official=item[0]))
  lifecycle_updates=[]
  for row in db.execute(query):
   previous=original_cells.get(row[:2])
   if previous is None:continue
   changes={c:dict(before=previous[i],after=row[i+2]) for i,c in enumerate(columns) if previous[i]!=row[i+2]}
   if changes:lifecycle_updates.append(dict(metric=row[0],period=row[1],changes=changes))
 return dict(database=str(database),counts=counts,conflicts=conflicts,lifecycleUpdatesFromBackup=lifecycle_updates,capturedAt=now,policy='Existing conflicting first-release cells retained; official dated revisions flow through the existing release-lifecycle triggers and all changed cells are audited against backup. Consensus never inferred from ISM. Retrospective captures are not verified pre-release captures.')

def build_panel(reports,source,out):
 frame=pd.read_csv(source);audit=[];before={c:int(frame[c].notna().sum()) for c in frame if re.match('ism_(services|mfg)_employment_(latest|change)$',c)}
 for idx,row in frame.iterrows():
  if row.target_month>='2026-11':raise ValueError('November excluded')
  cutoff=origin_cutoff(row)
  for kind,prefix in [('services','ism_services'),('manufacturing','ism_mfg')]:
   result=eligible_employment(reports,kind,row.target_month,cutoff)
   # Keep pre-2010 legacy data; audited period uses official eligible reports only.
   if row.target_month<'2010-01':continue
   for field in ['employment_latest','employment_change']:frame.loc[idx,prefix+'_'+field]=float('nan')
   if result is None:continue
   latest,previous=result
   frame.loc[idx,prefix+'_employment_latest']=latest['value']
   frame.loc[idx,prefix+'_employment_change']=round(latest['value']-previous['value'],1) if previous else float('nan')
   frame.loc[idx,prefix+'_reference_month']=latest['reference_month']
   if prefix+'_employment_latest_age' in frame:frame.loc[idx,prefix+'_employment_latest_age']=pd.Period(row.target_month,'M').ordinal-pd.Period(latest['reference_month'],'M').ordinal
   audit.append(dict(target=row.target_month,kind=kind,cutoff=str(cutoff),latest=latest,previous=previous))
 frame.to_csv(out/'reconstructed_inputs.csv',index=False)
 restored=pd.read_csv(out/'reconstructed_inputs.csv',float_precision='round_trip')
 pd.testing.assert_frame_equal(frame,restored,check_exact=True)
 (out/'feature-provenance.json').write_text(json.dumps(audit,indent=2))
 return dict(before=before,after={c:int(frame[c].notna().sum()) for c in before},sourceSha256=hashlib.sha256(source.read_bytes()).hexdigest(),panelSha256=hashlib.sha256((out/'reconstructed_inputs.csv').read_bytes()).hexdigest())

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--offline',action='store_true');args=p.parse_args()
 out=args.output;out.mkdir(parents=True,exist_ok=True);cache=out/'raw';cache.mkdir(exist_ok=True)
 if not args.offline:
  urls,pages=discover(cache);reports=[];errors=[]
  with ThreadPoolExecutor(max_workers=1) as pool:
   futures={pool.submit(fetch,u,cache):u for u in urls}
   for future in as_completed(futures):
    url=futures[future]
    try:
     raw=future.result();report=parse_report(raw,url);report['sha256']=hashlib.sha256(raw).hexdigest();reports.append(report)
    except Exception as exc:errors.append(dict(url=url,error=str(exc)))
    if (len(reports)+len(errors))%25==0:print(f'fetched {len(reports)} valid, {len(errors)} rejected',flush=True)
  reports.sort(key=lambda r:r['published_at'])
  (out/'reports.json').write_text(json.dumps(reports,indent=2));(out/'fetch-audit.json').write_text(json.dumps(dict(listings=pages,errors=errors),indent=2))
 else:reports=json.loads((out/'reports.json').read_text())
 # Some older annual announcements contain explicit revised index tables.
 # They are revisions, never original monthly releases or seasonal factors.
 audit=json.loads((out/'fetch-audit.json').read_text())
 known={(r['source_url'],r['kind']) for r in reports}
 for error in audit['errors']:
  url=error['url'];file=cache/(hashlib.sha256(url.encode()).hexdigest()+'.html')
  if 'annual-adjustments' not in url or not file.exists():continue
  raw=file.read_bytes()
  for report in parse_annual_revision(raw,url):
   if (url,report['kind']) not in known:
    report['sha256']=hashlib.sha256(raw).hexdigest();reports.append(report)
 reports.sort(key=lambda r:r['published_at'])
 (out/'reports.json').write_text(json.dumps(reports,indent=2))
 source=ROOT/'nfp_model/results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv'
 coverage=build_panel(reports,source,out)
 stored=store(reports,ROOT/'data/macro-with-release-history.db',out)
 (out/'backfill-summary.json').write_text(json.dumps(dict(reports=len(reports),coverage=coverage,storage=stored),indent=2))
 print(json.dumps(dict(reports=len(reports),coverage=coverage,counts=stored['counts'],conflicts=len(stored['conflicts'])),indent=2))

if __name__=='__main__':main()
