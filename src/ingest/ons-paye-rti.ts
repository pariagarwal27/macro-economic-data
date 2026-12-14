import { releaseHttp as fetch } from "./release-http";
import * as XLSX from "xlsx";
import * as cheerio from "cheerio";
import type { RawPoint } from "./transforms";
import { isFreshReleaseFetch } from "./release-fetch-context.js";

const DATASET_PAGE = "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/realtimeinformationstatisticsreferencetableseasonallyadjusted/current";
let cachedXlsx: { url:string; buf:Buffer; at:number } | null = null;
const CACHE_MS = 15*60*1000;
const BULLETIN = "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/bulletins/earningsandemploymentfrompayasyouearnrealtimeinformationuk/latest";
let employmentCache: {at: number; request: Promise<RawPoint[]>} | null = null;

export function findPayeEmploymentChartUrl(html: string): string {
  const $ = cheerio.load(html);
  const charts = $(".markdown-chart-container").filter((_, el) =>
    /payrolled employees,\s*seasonally adjusted,\s*uk/i.test($(el).find("h4").first().text()));
  if (charts.length !== 1) throw new Error("ONS UK payrolled employment chart not uniquely identified");
  const href = charts.find('a[data-gtm-type="download-chart-csv"]').attr("href");
  if (!href) throw new Error("ONS payrolled employment chart CSV link missing");
  const url = new URL(href, BULLETIN);
  if (url.origin !== "https://www.ons.gov.uk") throw new Error("Unexpected ONS chart URL");
  return url.toString();
}

export function parsePayeEmploymentChart(csv: string): RawPoint[] {
  const wb = XLSX.read(csv, { type: "string", raw: true });
  const rows = XLSX.utils.sheet_to_json<unknown[]>(wb.Sheets[wb.SheetNames[0]], { header: 1, raw: true, defval: null });
  const header = rows.findIndex(row => norm(row[0]) === "date" && norm(row[1]) === "payrolled employees" && norm(row[2]) === "flash estimate");
  if (header < 0) throw new Error("ONS employment chart columns not found");
  const months: Record<string, string> = {jan:"01",feb:"02",mar:"03",apr:"04",may:"05",jun:"06",jul:"07",aug:"08",sep:"09",oct:"10",nov:"11",dec:"12"};
  const points: RawPoint[] = [];
  for (const row of rows.slice(header + 1)) {
    const m = String(row[0] ?? "").trim().match(/^([A-Za-z]{3}) (\d{4})$/);
    if (!m || !months[m[1].toLowerCase()]) continue;
    const cell = row[1] == null || String(row[1]).trim() === "" ? row[2] : row[1];
    const value = Number(cell);
    if (!cell || !Number.isFinite(value) || value <= 0) throw new Error("Invalid ONS payrolled employment value");
    points.push({ date: `${m[2]}-${months[m[1].toLowerCase()]}-01`, value: value / 1000 });
  }
  points.sort(sortPoints);
  if (points.length < 100 || points.some((p, i) => i > 0 && new Date(p.date).getUTCFullYear() * 12 + new Date(p.date).getUTCMonth() !== new Date(points[i-1].date).getUTCFullYear() * 12 + new Date(points[i-1].date).getUTCMonth() + 1)) throw new Error("ONS payrolled employment history is incomplete");
  return points;
}

async function fetchOnspayeEmploymentLevel(): Promise<RawPoint[]> {
  const rows = await extractPaye("employment");

  return rows
    .filter((x): x is typeof x & { level: number } =>
      typeof x.level === "number" && Number.isFinite(x.level)
    )
    .map(x => ({
      date: x.date,
      value: x.level / 1000,
    }))
    .sort(sortPoints);

}

export async function fetchOnsPayeEmploymentChange(): Promise<RawPoint[]> {
  return payeMonthlyChanges(await fetchOnsPayeEmploymentLevel());
}
export function payeMonthlyChanges(points: RawPoint[]): RawPoint[] {
  const sorted = [...points].sort(sortPoints);
  return sorted.slice(1).map((point, i) => ({ date: point.date, value: Number((point.value - sorted[i].value).toFixed(3)) }));
}
export async function fetchOnsPayeEmploymentLevel(): Promise<RawPoint[]> {
  if (!isFreshReleaseFetch() && employmentCache && Date.now() - employmentCache.at < CACHE_MS) return employmentCache.request;
  const request = (async () => {
    const page = await fetch(BULLETIN, { cache: "no-store", signal: AbortSignal.timeout(30000) });
    if (!page.ok) throw new Error(`ONS PAYE bulletin ${page.status}`);
    const chart = await fetch(findPayeEmploymentChartUrl(await page.text()), { cache: "no-store", signal: AbortSignal.timeout(30000) });
    if (!chart.ok) throw new Error(`ONS PAYE chart ${chart.status}`);
    return parsePayeEmploymentChart(await chart.text());
  })();
  employmentCache = {at: Date.now(), request};
  try { return await request; }
  catch (error) { if (employmentCache?.request === request) employmentCache = null; throw error; }
}

export async function fetchOnsPayeMedianPayLevel(): Promise<RawPoint[]> {
  const rows = await extractPaye("pay");
  return rows.filter(x=>x.pay!=null).map(x=>({date:x.date,value:x.pay!})).sort(sortPoints);
}

async function loadPayeXlsx(): Promise<Buffer> {
  const now=Date.now();
  if(!isFreshReleaseFetch() && cachedXlsx && now-cachedXlsx.at<CACHE_MS) return cachedXlsx.buf;
  const url=await resolveLatestPayeXlsxUrl();
  const res=await fetch(url,{headers:{Accept:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","User-Agent":"macro-economy-tracker/1.0"},cache:"no-store"});
  if(!res.ok) throw new Error(`ONS PAYE xlsx ${res.status}`);
  const buf=Buffer.from(await res.arrayBuffer());
  if(buf.length<4 || buf[0]!==0x50 || buf[1]!==0x4b) throw new Error("ONS PAYE response was not an XLSX workbook");
  cachedXlsx={url,buf,at:now}; return buf;
}

type Row={date:string;level?:number;change?:number;pay?:number};

async function extractPaye(kind:"employment"|"pay"):Promise<Row[]> {
  const wb=XLSX.read(await loadPayeXlsx(),{type:"buffer",cellDates:true,cellNF:false});
  const candidates: Array<{score:number; rows: Row[]}> = [];
  for(const name of wb.SheetNames){
    const ws=wb.Sheets[name]; if(!ws) continue;
    const rows=XLSX.utils.sheet_to_json<unknown[]>(ws,{header:1,raw:true,defval:null});
    for(let h=0;h<Math.min(rows.length,80);h++){
      const header=(rows[h]??[]).map(v=>norm(v));
      const dateCol=header.findIndex(v=>/^(month|date|period|time)$/.test(v)||v.includes("month"));
      if(dateCol<0) continue;
      const levelCol=header.findIndex(v=>v.includes("payrolled")&&v.includes("employee")&&!v.includes("change")&&(/level|total|number|000|thousand|employee/.test(v)));
      const changeCol=header.findIndex(v=>v.includes("change")&&v.includes("payrolled"));
      const payCol=header.findIndex(v=>v.includes("median")&&v.includes("pay"));
      let score=0;
      if(kind==="employment" && levelCol>=0) score+=5;
      if(kind==="employment" && changeCol>=0) score+=3;
      if(kind==="pay" && payCol>=0) score+=6;
      if(!score) continue;
      const out:Row[]=[];
      for(let r=h+1;r<rows.length;r++){
        const row=rows[r]??[]; const date=monthToDate(row[dateCol]); if(!date) continue;
        const level=levelCol>=0?num(row[levelCol]):undefined; const change=changeCol>=0?num(row[changeCol]):undefined; const pay=payCol>=0?num(row[payCol]):undefined;
        if(level==null&&change==null&&pay==null) continue; out.push({date,level,change,pay});
      }
      if(out.length) candidates.push({score:score+Math.min(out.length/100,5),rows:out});
    }
  }
  candidates.sort((a,b)=>b.score-a.score);
  const best=candidates[0]?.rows??[];
  if(!best.length) throw new Error(`ONS PAYE ${kind} table not found in current workbook`);
  return dedupe(best);
}

async function resolveLatestPayeXlsxUrl():Promise<string>{
  const res=await fetch(DATASET_PAGE,{headers:{Accept:"text/html","User-Agent":"macro-economy-tracker/1.0"},cache:"no-store"});
  if(!res.ok) throw new Error(`ONS PAYE dataset page ${res.status}`);
  const html=await res.text(); const $=cheerio.load(html);
  const urls:string[]=[];
  $("a[href]").each((_,el)=>{const h=$(el).attr("href")??""; if(/\.xlsx(?:[?#]|$)/i.test(h)&&/rtisa/i.test(h)) urls.push(h.startsWith("http")?h:`https://www.ons.gov.uk${h}`);});
  const m=html.match(/(?:href|data-url)=["']([^"']*rtisa[^"']+\.xlsx(?:[^"']*)?)["']/i); if(m) urls.push(m[1]!.startsWith("http")?m[1]!:`https://www.ons.gov.uk${m[1]!}`);
  const unique=[...new Set(urls)]; if(!unique.length) throw new Error("ONS PAYE xlsx link not found on dataset page");
  return unique[0]!;
}

function norm(v:unknown):string{return String(v??"").trim().toLowerCase().replace(/\s+/g," ");}
function num(v:unknown):number|undefined{if(typeof v==="number"&&Number.isFinite(v))return v; const n=Number(String(v??"").replace(/,/g,"")); return Number.isFinite(n)?n:undefined;}
function monthToDate(v:unknown):string|null{
  if(v instanceof Date && !Number.isNaN(v.getTime())) return `${v.getUTCFullYear()}-${String(v.getUTCMonth()+1).padStart(2,"0")}-01`;
  const s=String(v??"").trim(); const m=s.match(/^(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})$/i);
  if(!m) return null; const months={january:"01",february:"02",march:"03",april:"04",may:"05",june:"06",july:"07",august:"08",september:"09",october:"10",november:"11",december:"12"} as Record<string,string>; return `${m[2]}-${months[m[1]!.toLowerCase()]}-01`;
}
function dedupe(rows:Row[]):Row[]{const m=new Map<string,Row>(); for(const r of rows)m.set(r.date,r); return [...m.values()].sort((a,b)=>a.date.localeCompare(b.date));}
function sortPoints(a:RawPoint,b:RawPoint){return a.date.localeCompare(b.date);}
