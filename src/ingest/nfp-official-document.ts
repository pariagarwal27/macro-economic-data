import { load } from 'cheerio';
import { createHash } from 'node:crypto';
import { executeSql } from '../db';
import { initializeNfpInputHistory } from './nfp-input-history';
import type { NfpModelRelease } from '../lib/nfp-live-model';
import {ismNewswireUrls} from '../lib/nfp-ism-source';

export type OfficialNfpKind='bls'|'ism-services'|'ism-manufacturing';
const MONTHS=['January','February','March','April','May','June','July','August','September','October','November','December'];
const SECTORS:Record<string,string>={
 'Mining and logging':'mining_logging',Construction:'construction',Manufacturing:'manufacturing',
 'Trade, transportation, and utilities':'trade_transport_utilities',Information:'information',
 'Financial activities':'financial','Professional and business services':'professional_business',
 'Private education and health services':'education_health','Leisure and hospitality':'leisure',
 'Other services':'other_services',Government:'government',
};
function documentText(content:string) {
 if(!/<(?:html|table|body)[\s>]/i.test(content)) return content.replace(/^L\d+:\s?/gm,'').replace(/\^\{[^}]*\}/g,'');
 const $=load(content);
 $('tr').each((_,row)=>{$(row).replaceWith('\n'+$(row).find('th,td').toArray().map(c=>$(c).text().replace(/\s+/g,' ').trim()).join(' | ')+'\n');});
 $('h1,h2,h3,p,caption').each((_,el)=>{$(el).append('\n');});
 return $('body').text().replace(/\u00a0/g,' ');
}
export function parseOfficialNfpDocument(kind:OfficialNfpKind,content:string):NfpModelRelease[] {
 const text=documentText(content);
 const coded=text.match(/(20\d{2})\s*M(\d{2})\s*Results/i);
 const title=text.match(new RegExp(`(${MONTHS.join('|')})\\s+(20\\d{2})\\s+ISM[^\\n]{0,70}(?:Report|PMI)`,'i'));
 const named=text.match(new RegExp(`EMPLOYMENT SITUATION\\s*[-–—]\\s*(${MONTHS.join('|')})\\s+(20\\d{2})`,'i'));
 const period=coded?`${coded[1]}-${coded[2]}`:title||named?(()=>{const m=(title||named)!;return `${m[2]}-${String(MONTHS.findIndex(n=>n.toLowerCase()===m[1].toLowerCase())+1).padStart(2,'0')}`;})():null;
 if(!period) throw new Error('Official report reference month is missing');
 const rows:NfpModelRelease[]=[];
 const add=(metricId:string,value:number,month=period)=>{
  if(!Number.isFinite(value))throw new Error('Nonfinite official value');
  rows.push({metricId,periodDate:month+'-01',releasedAt:'',value});
 };
 if(kind==='bls') {
  const section=text.split(/Table B-1\./)[1]?.split(/Table B-2\./)[0];
  if(!section||!/In thousands/.test(section)||!/Seasonally adjusted/i.test(section))throw new Error('BLS table units or seasonal adjustment unavailable');
  let total:number|undefined;
  for(const line of section.split('\n')) {
   const cells=line.split('|').map(s=>s.trim());
   const label=cells[0];
   if(!Object.hasOwn(SECTORS,label)&&label!=='Total nonfarm')continue;
   const values=cells.slice(1).map(s=>Number(s.replace(/,/g,'')));
   if(values.length<5||values.some(v=>!Number.isFinite(v)))throw new Error('Invalid BLS sector row');
   const change=values.at(-1)!;
   if(label==='Total nonfarm')total=change;else add('nfp-sector-'+SECTORS[label],change);
  }
  if(rows.length!==11||total==null||Math.abs(rows.reduce((s,r)=>s+r.value,0)-total)>1)
   throw new Error('BLS sector coverage or sum check failed');
 } else {
  const series=kind==='ism-services'?'services':'manufacturing';
  if(!new RegExp(series,'i').test(text))throw new Error('Wrong ISM series');
  const previous=new Date(period+'-01T00:00:00Z');previous.setUTCMonth(previous.getUTCMonth()-1);
  const prev=previous.toISOString().slice(0,7);
  const components:Record<string,string>={Employment:'employment',
   [series==='services'?'Services PMI':'Manufacturing PMI']:'pmi'};
  if(series==='services') {components['Business Activity/Production']='business-activity';components['New Orders']='new-orders';}
  for(const [label,component] of Object.entries(components)) {
   const line=text.split('\n').find(l=>{
    const name=l.split('|')[0].replace(/[®*#]/g,'').trim();
    return (name===label||(label==='Business Activity/Production'&&name==='Business Activity'))&&l.includes('|');
   });
   const values=line?.split('|').slice(1,3).map(s=>Number(s.trim()));
   if(!values||values.length!==2||values.some(v=>!Number.isFinite(v)||v<0||v>100))throw new Error('Missing ISM component '+label);
   const metric='us-ism-'+series+'-'+component;
   add(metric,values[0]);add(metric,values[1],prev);
  }
 }
 return rows;
}

export async function storeOfficialNfpDocument(kind:OfficialNfpKind,url:string,content:string,format:'html'|'web-tool-text') {
 const host=new URL(url).hostname;
 const issuerNewswire=kind!=='bls'&&host==='www.prnewswire.com'&&
  /(?:News provided by|SOURCE)\s+Institute for Supply Management/i.test(documentText(content).replace(/\s+/g,' '));
 if(kind==='bls'?!/(^|\.)bls\.gov$/.test(host):!/(^|\.)ismworld\.org$/.test(host)&&!issuerNewswire)throw new Error('Unexpected official source domain or publisher');
 const rows=parseOfficialNfpDocument(kind,content);
 await initializeNfpInputHistory();
 const capturedAt=new Date().toISOString();
 const hash=createHash('sha256').update(content).digest('hex');
 await executeSql(`CREATE TABLE IF NOT EXISTS nfp_official_documents (
  sha256 TEXT PRIMARY KEY,kind TEXT NOT NULL,source_url TEXT NOT NULL,captured_at TEXT NOT NULL,
  format TEXT NOT NULL,body TEXT NOT NULL,checks_json TEXT NOT NULL)`);
 await executeSql({sql:'INSERT OR IGNORE INTO nfp_official_documents VALUES (?,?,?,?,?,?,?)',args:[hash,kind,url,capturedAt,format,content,
  JSON.stringify({domain:true,period:true,units:true,extraction:true,sectorSum:kind==='bls',
   publicationTime:'conservative capture-time bound; exact original timestamp not certified'})]});
 for(const row of rows) {
  const latest=(await executeSql({sql:`SELECT value FROM nfp_input_history WHERE metric_id=? AND period_date=? AND source_url=?
   ORDER BY captured_at DESC,id DESC LIMIT 1`,args:[row.metricId,row.periodDate,url]})).rows[0];
  if(latest&&Number(latest.value)===row.value)continue;
  await executeSql({sql:`INSERT OR IGNORE INTO nfp_input_history
  (identity_key,metric_id,period_date,value,published_at,captured_at,origin,declared_source,source_url,units,vintage,capture_kind,evidence_status)
  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)`,args:[`official:${hash}:${row.metricId}:${row.periodDate}`,row.metricId,row.periodDate,row.value,
   capturedAt,capturedAt,'official_document',kind,url,kind==='bls'?'thousands':'index',hash,'official_document',
   'source_extraction_checked_publication_bound']});
 }
 return {kind,rows:rows.length,hash,capturedAt};
}

/** Verified B-1 headline, used only for scoring forecasts after publication. */
export function parseOfficialNfpOutcome(content:string){
 const sectors=parseOfficialNfpDocument('bls',content);
 const section=documentText(content).split(/Table B-1\./)[1]?.split(/Table B-2\./)[0];
 const line=section?.split('\n').find(l=>l.split('|')[0].trim()==='Total nonfarm');
 const actualK=Number(line?.split('|').at(-1)?.trim().replace(/,/g,''));
 if(!line||!Number.isFinite(actualK))throw new Error('Official headline unavailable');
 return {targetMonth:sectors[0].periodDate.slice(0,7),actualK};
}

let retryAt=0;
let lastCapture={errors:[] as string[],captured:[] as string[],attemptedAt:null as string|null};
async function officialHtml(url:string,kind?:OfficialNfpKind):Promise<string>{
 try{
  const response=await fetch(url,{signal:AbortSignal.timeout(15000),headers:{'User-Agent':'Mozilla/5.0'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const body=await response.text();
  if(kind)parseOfficialNfpDocument(kind,body);
  return body;
 }catch(error){
  if(kind==='bls')throw error;
  const {chromium}=await import('playwright');
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
   const page=await browser.newPage();
   await page.goto(url,{waitUntil:'domcontentloaded',timeout:25000});
   if(kind)await page.waitForFunction(()=>document.querySelectorAll('tr').length>3,undefined,{timeout:10000});
   return await page.content();
  }finally{await browser.close();}
 }
}
export function assertOfficialNfpReportMonth(kind:OfficialNfpKind,rows:readonly NfpModelRelease[],targetMonth:string) {
 const previous=new Date(targetMonth+'-01T00:00:00Z');previous.setUTCMonth(previous.getUTCMonth()-1);
 const expected=kind==='bls'?previous.toISOString().slice(0,7):targetMonth;
 const newest=rows.map(row=>row.periodDate.slice(0,7)).sort().at(-1);
 if(newest!==expected)throw new Error(`Official ${kind} report covers ${newest}, expected ${expected}`);
}
export async function refreshOfficialNfpDocuments(targetMonth:string) {
 if(Date.now()<retryAt)return {skipped:true,...lastCapture};
 retryAt=Date.now()+5*60_000;
 const errors:string[]=[],captured:string[]=[];
 const names=MONTHS[Number(targetMonth.slice(5))-1].toLowerCase();
 const urls:Array<[OfficialNfpKind,string]>=[['bls','https://www.bls.gov/news.release/empsit.htm'],
  ['ism-manufacturing',`https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/pmi/${names}/`],
  ['ism-services',`https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/${names}/`]];
 await Promise.all(urls.map(async([kind,url])=>{
  try {
   const body=await officialHtml(url,kind);
   assertOfficialNfpReportMonth(kind,parseOfficialNfpDocument(kind,body),targetMonth);
   await storeOfficialNfpDocument(kind,url,body,'html');
   captured.push(kind);
  } catch(error) {
   console.warn('NFP official document',kind,error instanceof Error?error.message:String(error));
   if(kind==='bls'){errors.push(`${kind}: ${error instanceof Error?error.message:String(error)}`);return;}
   try{
    const listing=load(await officialHtml('https://www.prnewswire.com/news/institute-for-supply-management/'));
    const links=listing('a[href]').toArray().map(a=>({title:listing(a).text().replace(/\s+/g,' '),
     url:new URL(listing(a).attr('href')!,'https://www.prnewswire.com').href}));
    const candidates=ismNewswireUrls(kind,targetMonth,links);
    if(!candidates.length)throw new Error('Target-month publisher release not yet listed');
    for(const candidate of candidates){
     const body=await officialHtml(candidate,kind);
     assertOfficialNfpReportMonth(kind,parseOfficialNfpDocument(kind,body),targetMonth);
     await storeOfficialNfpDocument(kind,candidate,body,'html');
     captured.push(kind);
     break;
    }
   }catch(fallback){
    const message=`${kind}: ${fallback instanceof Error?fallback.message:String(fallback)}`;
    errors.push(message);console.warn('NFP ISM publisher fallback',message);
   }
  }
 }));
 lastCapture={errors,captured,attemptedAt:new Date().toISOString()};
 return {skipped:false,...lastCapture};
}
