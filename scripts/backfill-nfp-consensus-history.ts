import { loadEnvConfig } from '@next/env';
import fs from 'node:fs';
import { createHash } from 'node:crypto';
loadEnvConfig(process.cwd());

async function main() {
 const { parseInvestingNumber,investingLondonTime }=await import('../src/ingest/investing-calendar');
 const { parseBlsEmpsitRelease }=await import('../src/ingest/bls-releases');
 const { initializeNfpInputHistory }=await import('../src/ingest/nfp-input-history');
 const { executeSql,getClient }=await import('../src/db');
 await initializeNfpInputHistory();
 await executeSql(`CREATE TABLE IF NOT EXISTS nfp_historical_consensus_archive
  (reference_month TEXT PRIMARY KEY,release_at TEXT NOT NULL,actual REAL NOT NULL,consensus REAL NOT NULL,
   archive_file TEXT NOT NULL,archive_sha256 TEXT NOT NULL,source_url TEXT NOT NULL,official_checked INTEGER NOT NULL,
   official_body_sha256 TEXT,captured_at TEXT NOT NULL,limitations TEXT NOT NULL)`);
 const reports=[];
 const root='data/reports/nfp-official-backfill/';
 try {
  for(const year of [2024,2025,2026]) {
   const file=`data/investing/${year}-US-history.json`,bytes=fs.readFileSync(file);
   const archiveHash=createHash('sha256').update(bytes).digest('hex');
   const archive=JSON.parse(bytes.toString()) as {rows:Array<Record<string,unknown>>};
   for(const row of archive.rows) {
    const event=String(row.event??'');
    const month=event.match(/^Nonfarm Payrolls\s*\((Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\)$/i);
    if(!month||typeof row.date!=='string'||typeof row.time!=='string')continue;
    const forecast=parseInvestingNumber(row.forecast),archived=parseInvestingNumber(row.actual);
    if(forecast==null||archived==null)continue;
    const m=['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'].indexOf(month[1].toLowerCase())+1;
    const y=Number(row.date.slice(0,4))-(m>Number(row.date.slice(5,7))?1:0);
    const period=`${y}-${String(m).padStart(2,'0')}`;
    const releaseAt=investingLondonTime(row.date,row.time);
    if(Date.parse(releaseAt)>Date.now())continue;
    const stamp=row.date.slice(5,7)+row.date.slice(8,10)+row.date.slice(0,4);
    const url=`https://www.bls.gov/news.release/archives/empsit_${stamp}.htm`;
    let actual=archived/1000,checked=false,hash:string|null=null,issue:string|null=null;
    try {
     const response=await fetch(url,{signal:AbortSignal.timeout(12000)});
     if(!response.ok)throw new Error('HTTP '+response.status);
     const body=await response.text(),parsed=parseBlsEmpsitRelease(body);
     if(parsed.period?.slice(0,7)!==period||parsed.nfpChange==null)throw new Error('Official first-print period/headline not extractable');
     actual=parsed.nfpChange.value;checked=true;hash=createHash('sha256').update(body).digest('hex');
     fs.writeFileSync(root+`bls-first-print-${period}.html`,body);
    } catch(error) {issue=error instanceof Error?error.message:String(error);}
    const captured=new Date().toISOString();
    const limitations='Investing consensus imported from local archive today; original pre-release capture and forecast vintage are not certified.';
    await executeSql({sql:'INSERT OR IGNORE INTO nfp_historical_consensus_archive VALUES (?,?,?,?,?,?,?,?,?,?,?)',
     args:[period,releaseAt,actual,forecast/1000,file,archiveHash,url,Number(checked),hash,captured,limitations]});
    await executeSql({sql:`INSERT OR IGNORE INTO nfp_input_history
     (identity_key,metric_id,period_date,value,published_at,captured_at,expected_value,origin,declared_source,source_url,units,vintage,capture_kind,evidence_status)
     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)`,args:[`paired:${archiveHash}:${period}`,'us-nfp',period+'-01',actual,
      releaseAt,captured,forecast/1000,'historical_consensus_archive',checked?'BLS first print + Investing consensus':'Investing local archive',
      checked?url:'https://www.investing.com/economic-calendar/nonfarm-payrolls-227','thousands',archiveHash,
      'authorized_consensus_backfill','conditional_consensus_vintage']});
    reports.push({period,actual,consensus:forecast/1000,officialChecked:checked,archiveActual:archived/1000,issue});
   }
  }
  fs.writeFileSync(root+'historical-consensus-report.json',JSON.stringify({capturedAt:new Date().toISOString(),
   source:'Existing Investing archive; user authorized',limitations:'Conditional historical consensus; does not enable verified production.',reports},null,2));
  console.log(JSON.stringify({imported:reports.length,officialFirstPrintsChecked:reports.filter(r=>r.officialChecked).length}));
 } finally {getClient().close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
