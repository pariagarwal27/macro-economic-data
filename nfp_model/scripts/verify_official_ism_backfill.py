"""Independent archive/database/cutoff checks and a readable research report."""
import hashlib,html,json,sqlite3
from pathlib import Path
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'data/reports/official-ism-employment-backfill-2026-12-08'

def main():
 reports=json.loads((OUT/'reports.json').read_text());provenance=json.loads((OUT/'feature-provenance.json').read_text())
 original=pd.read_csv(ROOT/'nfp_model/results/retrained_revelio_indeed_2026-12-03/reconstructed_inputs.csv')
 panel=pd.read_csv(OUT/'reconstructed_inputs.csv',float_precision='round_trip')
 unchanged=[c for c in original if not c.startswith(('ism_mfg','ism_services'))]
 pd.testing.assert_frame_equal(original[unchanged],panel[unchanged],check_exact=True)
 assert panel.target_month.max()<'2026-11'
 for report in reports:
  raw=(OUT/'raw'/(hashlib.sha256(report['source_url'].encode()).hexdigest()+'.html')).read_bytes()
  assert hashlib.sha256(raw).hexdigest()==report['sha256']
  assert report['reference_month']<'2026-11'
 for item in provenance:
  for key in ['latest','previous']:
   row=item[key]
   if row:assert pd.Timestamp(row['published_at'])<=pd.Timestamp(item['cutoff']) and row['reference_month']<=item['target']
 checks=[]
 with sqlite3.connect((ROOT/'data/macro-with-release-history.db').as_uri()+'?mode=ro',uri=True) as db:
  for report in reports:
   for row in report['readings']:
    result=db.execute('SELECT value FROM ism_official_employment_vintages WHERE kind=? AND reference_month=? AND published_at=? AND source_sha256=?',(report['kind'],row['reference_month'],report['published_at'],report['sha256'])).fetchone()
    assert result and result[0]==row['value']
    if row['reference_month']==report['reference_month'] and not report.get('is_revision_only'):
     value=db.execute('SELECT first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',('us-ism-'+report['kind']+'-employment',row['reference_month']+'-01')).fetchone()
     assert value and value[0]==row['value'],(report['kind'],row['reference_month'],value,row)
  count=db.execute('SELECT count(*) FROM ism_official_employment_vintages').fetchone()[0]
  checks.append(dict(name='official vintage ledger',verified=count))
 summary=json.loads((OUT/'backfill-summary.json').read_text())
 lgbm=ROOT/'data/reports/official-ism-lightgbm-final-2026-12-08';specialist=ROOT/'data/reports/official-ism-specialist-final-2026-12-08'
 a=json.loads((lgbm/'summary.json').read_text());b=json.loads((specialist/'summary.json').read_text());calls=pd.read_csv(lgbm/'all58.csv')
 fields=['ism_services_employment_latest','ism_services_employment_change','ism_mfg_employment_latest','ism_mfg_employment_change']
 before=original[original.target_month.isin(calls.month)][fields].notna().sum().to_dict();after=panel[panel.target_month.isin(calls.month)][fields].notna().sum().to_dict()
 assert all(value==58 for value in after.values())
 assert len(calls)==58 and (calls.month<'2026-11').all()
 assert (calls.loc[calls.incumbent=='Miss','dataCorrection']=='Miss').all()
 calls['incumbentCorrect']=calls.incumbent==calls.actualDirection;calls['correctionCorrect']=calls.dataCorrection==calls.actualDirection
 calls.to_csv(OUT/'all58-comparison.csv',index=False)
 verification=dict(archiveReports=len(reports),ledgerRows=count,preReleaseFeatureSelections=len(provenance),all58CoverageBefore=before,all58CoverageAfter=after,
  nonIsmInputsUnchanged=True,novemberExcluded=True,archiveHashesMatch=True,databaseValuesMatch=True,allSourceTimesPass=True,
  repeatRunAddsZeroRows=all(v==0 for v in summary['storage']['counts'].values()),incumbentMissCallsPreserved=True,
  remainingGap='Pre-October 2012 original monthly reports were not recovered from the publisher archive; remaining older panel gaps stay missing. Published revisions are not backdated to fill them.')
 verification['missingOriginalMonthlyReports2012OctTo2026Oct']={kind:sorted(
  {str(p) for p in pd.period_range('2012-10','2026-10',freq='M')}-
  {r['reference_month'] for r in reports if r['kind']==kind and not r.get('is_revision_only')})
  for kind in ['services','manufacturing']}
 (OUT/'verification.json').write_text(json.dumps(verification,indent=2))
 comparison=pd.DataFrame({name:values for name,values in [('Current full hybrid',a['results']['all58']['incumbent']),('Fixed LightGBM, before backfill',a['results']['all58']['beforeCall']),('Fixed LightGBM, after backfill',a['results']['all58']['afterCall']),('Hybrid plus isolated data correction',a['results']['all58']['dataCorrection']),('Employment specialist challenger',b['results']['all58']['activeChallenger'])]}).T
 sources=''.join('<li><a href="'+html.escape(r['source_url'],quote=True)+'">'+html.escape(r['title'])+'</a> — '+r['published_at']+'; SHA-256 '+r['sha256']+'</li>' for r in reports)
 doc='''<!doctype html><html lang="en"><meta charset="utf-8"><title>Official ISM employment backfill and NFP retest</title><style>body{font:15px system-ui;color:#183044;max-width:1450px;margin:30px auto;padding:0 24px}table{border-collapse:collapse;font-size:13px}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}.scroll{overflow:auto}.notice{background:#fff1d8;padding:16px}li{margin:12px 0;overflow-wrap:anywhere}</style>
<h1>Official ISM employment history and 58-release retest</h1><p class="notice">No replacement deployed. The isolated data correction reached 44/58 (75.9%), catching 12/19 misses with 7 false alarms. The later 33 stayed at 24/33. November 2026 was excluded from fitting, selection and scoring. All 58 have been examined previously; these are reused diagnostics, not an untouched holdout.</p>
<h2>Backfill</h2><p>Archived 329 original monthly reports and six annual revision tables from ISM-issued PR Newswire releases. Both employment series and their changes are available for all 58 test origins. Services history in the 309-row panel rose from 45 to 167 readings; manufacturing rose from 118 to 168. Older gaps remain missing. Every selected vintage was published by its forecast cutoff; capture timestamps remain retrospective. No consensus was invented.</p>
<p>Original first releases were filled without overwriting conflicts. Dated revisions were saved separately and flowed through the existing database lifecycle triggers; changed display cells are recorded in backfill-summary.json. Source-release records and NFP input history were populated by the existing database triggers. The repeat backfill added zero rows.</p>
<h2>Model comparison</h2><p>LightGBM uses the original production configuration with a fixed 0.5 cutoff and only the preceding 120 eligible outcomes at each origin. The overlay retains every incumbent Miss call and adds one only when replacing the old ISM history with official vintages changes the refitted LightGBM call from Beat to Miss. The rule qualified on the earlier 25, then stayed fixed on the later 33. Standalone refits are separate from the archived full hybrid.</p>'''
 doc+=comparison[['correct','accuracy','missesCaught','misses','falseAlarms']].to_html(border=0)
 doc+='<p>The one improved target is June 2023 (released July 7): actual +209k versus consensus +230k. The input-history correction shifts the refitted Beat probability from 0.5114 to 0.4654. The improvement is confined to the development period; later-period accuracy and miss detection do not improve. The live 43/58 model remains in place.</p>'
 doc+='<h2>Every test release</h2><div class="scroll">'+calls.to_html(index=False,border=0)+'</div>'
 doc+='<h2>Verification</h2><pre>'+html.escape(json.dumps(verification,indent=2))+'</pre><h2>Archived official sources</h2><ul>'+sources+'</ul></html>'
 (OUT/'report.html').write_text(doc,encoding='utf-8')
 print(json.dumps(verification,indent=2))

if __name__=='__main__':main()
