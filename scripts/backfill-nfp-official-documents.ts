import { loadEnvConfig } from '@next/env';
import fs from 'node:fs';
loadEnvConfig(process.cwd());

async function main() {
 const { storeOfficialNfpDocument }=await import('../src/ingest/nfp-official-document');
 const { getClient }=await import('../src/db');
 const root='data/reports/nfp-official-backfill/';
 const reports=[];
 try {
  for(const [kind,file,url] of [
   ['bls','bls-october-2026','https://www.bls.gov/news.release/archives/empsit_11062026.htm'],
   ['ism-manufacturing','ism-manufacturing-november-2026','https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/pmi/november/'],
   ['ism-services','ism-services-october-2026','https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/october/'],
  ] as const) {
   let content=fs.readFileSync(root+file+'.web.txt','utf8');
   if(kind==='bls') {
    const second=fs.readFileSync(root+'bls-october-2026-part2.web.txt','utf8');
    const numbered=[...new Set((content+'\n'+second).split('\n').filter(line=>/^L\d+:/.test(line)))];
    numbered.sort((a,b)=>Number(a.match(/^L(\d+)/)![1])-Number(b.match(/^L(\d+)/)![1]));
    content=content.split('\n').slice(0,2).join('\n')+'\n'+numbered.join('\n');
   }
   reports.push(await storeOfficialNfpDocument(kind,url,content,'web-tool-text'));
  }
  fs.writeFileSync(root+'import-report.json',JSON.stringify({importedAt:new Date().toISOString(),reports,
   scope:'Official document text retrieved by web tool. Numeric extraction, units, reference period, and sector sum checked. Publication availability bounded by actual capture; full model evidence remains incomplete.'},null,2));
  console.log(reports);
 } finally {getClient().close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
