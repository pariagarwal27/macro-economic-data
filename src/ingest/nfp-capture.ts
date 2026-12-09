import AdmZip from "adm-zip";
import { load } from "cheerio";
import { createHash } from "node:crypto";
import { executeSql } from "@/db";
import { nfpCutoff } from "@/lib/nfp-input-contract";
import type { NfpCalendarEvent, NfpModelRelease } from "@/lib/nfp-live-model";
import { initializeNfpInputHistory } from './nfp-input-history';

const archiveUrl = "https://www.bls.gov/web/empsit/cesvinall.zip";
const adpArchiveUrl = "https://mediacenter.adp.com/press-releases?o=";
const ADP_SECTORS = [
  ["natural_resources_mining", /Natural resources\s*(?:[/&]|and)\s*mining/i],
  ["construction", /Construction/i],
  ["manufacturing", /Manufacturing/i],
  ["trade_transportation_utilities", /Trade\s*[/,]\s*transportation\s*(?:\/|,\s*(?:and\s+)?)\s*utilities/i],
  ["information", /Information/i],
  ["financial_activities", /Financial activities/i],
  ["professional_business_services", /Professional\s*(?:[/&]|and)\s*business services/i],
  ["education_health_services", /Education\s*(?:[/&]|and)\s*health services/i],
  ["leisure_hospitality", /Leisure\s*(?:[/&]|and)\s*hospitality/i],
  ["other_services", /Other services/i],
] as const;
let initialized: Promise<void> | undefined;
let nextAdpAttempt = 0;

export function initializeNfpCapture() {
  return initialized ??= installCapture().catch(error => { initialized = undefined; throw error; });
}

async function installCapture() {
  await executeSql(`CREATE TABLE IF NOT EXISTS nfp_consensus_capture (
    release_at TEXT NOT NULL, period TEXT NOT NULL, forecast REAL NOT NULL,
    imported_at TEXT NOT NULL, captured_at TEXT NOT NULL,
    UNIQUE(release_at,period,imported_at,forecast))`);
  for(const action of ['INSERT','UPDATE']) await executeSql(`DROP TRIGGER IF EXISTS nfp_capture_${action}`);
  const columns=await executeSql('PRAGMA table_info(nfp_consensus_capture)');
  if(!columns.rows.some(row=>row.name==='source'))
    await executeSql("ALTER TABLE nfp_consensus_capture ADD COLUMN source TEXT NOT NULL DEFAULT 'investing'");
  const clock = "strftime('%Y-%m-%dT%H:%M:%fZ','now')";
  const select = (prefix: string, from: string) => {
    const col = (name: string) => prefix + name;
    return `INSERT OR IGNORE INTO nfp_consensus_capture (release_at,period,forecast,imported_at,captured_at,source)
      SELECT ${col("released_at")}, coalesce(${col("period_date")},''), ${col("forecast")},
      ${col("imported_at")}, ${clock}, ${col("source")} ${from}
      WHERE ${col("source")} IN ('investing','showmytrades') AND ${col("metric_id")}='us-nfp'
      AND ${col("forecast")} IS NOT NULL AND ${col("actual")} IS NULL
      AND julianday(${col("released_at")}) > julianday('now')
      AND julianday(${col("imported_at")}) <= julianday('now')`;
  };
  for (const action of ["INSERT","UPDATE"]) {
    await executeSql(`CREATE TRIGGER IF NOT EXISTS nfp_capture_v2_${action} AFTER ${action} ON calendar_events
      BEGIN ${select("NEW.", "")}; END`);
  }
  await executeSql(select("", "FROM calendar_events"));
  await executeSql(`CREATE TABLE IF NOT EXISTS nfp_sector_capture (
    period TEXT PRIMARY KEY, leisure REAL NOT NULL, financial REAL NOT NULL,
    captured_at TEXT NOT NULL, archive_sha256 TEXT NOT NULL)`);
  await executeSql(`CREATE TABLE IF NOT EXISTS nfp_adp_industry_capture (
    period TEXT NOT NULL, release_date TEXT NOT NULL, source_url TEXT NOT NULL,
    captured_at TEXT NOT NULL, source_sha256 TEXT NOT NULL, values_json TEXT NOT NULL,
    UNIQUE(period, source_url, source_sha256))`);
  await executeSql("CREATE INDEX IF NOT EXISTS nfp_adp_industry_capture_period_idx ON nfp_adp_industry_capture(period, captured_at)");
}

export function sectorChange(csv: string, period: string) {
  const lines = csv.trim().split(/\r?\n/);
  const [year, month] = period.split("-").map(Number);
  const label = (offset: number) => new Date(Date.UTC(year, month-1+offset, 1))
    .toLocaleDateString("en-US",{month:"short",year:"2-digit",timeZone:"UTC"}).replace(" ", "_");
  const header = lines[0].split(",");
  const row = lines.slice(1).find(line => {
    const [y,m] = line.split(",",2);
    return Number(y) === year && Number(m) === month;
  })?.split(",");
  const values = [0,-1].map(offset => row?.[header.lastIndexOf(label(offset))]?.trim());
  if (values.some(value => !value || !Number.isFinite(Number(value)))) return null;
  return Number(values[0]) - Number(values[1]);
}

let nextAttempt = 0;
export async function capturedNfpInputs(targetMonth: string, releaseAt: string, asOf: Date, updated=false) {
  await initializeNfpCapture();
  const cutoff = updated?asOf.toISOString():nfpCutoff(releaseAt, asOf.toISOString());
  const captureDeadline = updated?releaseAt:nfpCutoff(releaseAt);
  const previous = new Date(targetMonth + "-01T00:00:00Z");
  previous.setUTCMonth(previous.getUTCMonth()-1);
  const period = previous.toISOString().slice(0,7);
  const query = {sql:"SELECT * FROM nfp_sector_capture WHERE period=? AND captured_at<=?",args:[period,cutoff]};
  let sector = (await executeSql(query)).rows[0];
  if (!sector && Date.now() <= Date.parse(captureDeadline) && Date.now() >= nextAttempt) {
    nextAttempt = Date.now()+3600000;
    try {
      const response = await fetch(archiveUrl,{signal:AbortSignal.timeout(20000)});
      if (!response.ok) throw new Error("BLS HTTP " + response.status);
      const bytes = Buffer.from(await response.arrayBuffer());
      const zip = new AdmZip(bytes);
      const values = ["700000","550000"].map(code => sectorChange(zip.readAsText("tri_"+code+"_SA.csv"),period));
      const captured = new Date().toISOString();
      if (values.every(v=>v!==null) && captured<=captureDeadline) {
        await executeSql({sql:"INSERT OR IGNORE INTO nfp_sector_capture VALUES (?,?,?,?,?)",
          args:[period,...values,captured,createHash("sha256").update(bytes).digest("hex")]});
      }
    } catch (error) { console.warn("NFP sector capture:",error); }
    sector = (await executeSql(query)).rows[0];
  }
  const releases: NfpModelRelease[] = sector ? ["leisure","financial"].map(key=>({
    metricId:"nfp-sector-"+key, periodDate:period+"-01", releasedAt:String(sector.captured_at), capturedAt:String(sector.captured_at),value:Number(sector[key])
  })) : [];
  const snapshots = await executeSql({sql:`SELECT forecast,captured_at,source FROM nfp_consensus_capture
    WHERE release_at=? AND substr(period,1,7)=? AND captured_at<=?
    ORDER BY ${updated?"CASE source WHEN 'investing' THEN 0 ELSE 1 END,":""} imported_at DESC,captured_at DESC,rowid DESC LIMIT 1`,args:[releaseAt,targetMonth,cutoff]});
  const events: NfpCalendarEvent[] = snapshots.rows.map(row=>({metricId:"us-nfp",source:String(row.source),
    forecast:Number(row.forecast),releasedAt:releaseAt,importedAt:String(row.captured_at)}));
  const adpIndustry = await captureAdpIndustries(targetMonth, releaseAt, asOf,updated);
  return {releases,events,adpIndustry};
}

function adpTargetMonth(title: string, releaseDate: string) {
  const match = title.match(/\bin\s+(January|February|March|April|May|June|July|August|September|October|November|December)\b/i);
  if (!match) return null;
  const month = new Date(`${match[1]} 1, 2000`).getMonth() + 1;
  const release = new Date(`${releaseDate}T00:00:00Z`);
  const year = release.getUTCFullYear() - (month > release.getUTCMonth() + 1 ? 1 : 0);
  return `${year}-${String(month).padStart(2,"0")}`;
}

export function parseAdpIndustryReport(html: string) {
  const text = load(html)("body").text().replace(/\u00a0/g," ").replace(/\s+/g," ");
  const match = text.match(/Change by (?:Industry(?: Sector)?|Sector)(.*?)(?:Change by U\.S\. Regions|Change by Region)/i);
  if (!match) return null;
  const section = match[1];
  const values: Record<string,number> = {};
  for (const [name, pattern] of ADP_SECTORS) {
    const found = section.match(new RegExp(`${pattern.source}[^\\d+\\-]{0,30}([+\\-]?\\s*\\d[\\d,]*)`,"i"));
    if (found) values[name] = Number(found[1].replace(/[ ,]/g,""));
  }
  const headline=text.match(/Change in U\.S\. Private Employment:\s*([+\-]?\s*\d[\d,]*)/i);
  const headlineJobs=headline?Number(headline[1].replace(/[ ,]/g,'')):NaN;
  return Object.keys(values).length === ADP_SECTORS.length && Number.isFinite(headlineJobs)
    ? {values,headlineJobs} : null;
}

async function fetchAdpReport(targetMonth: string) {
  for (let offset=0; offset<=20; offset+=5) {
    const indexResponse = await fetch(adpArchiveUrl+offset,{signal:AbortSignal.timeout(15000),
      headers:{"User-Agent":"Mozilla/5.0 (compatible; macro-economy-tracker/1.0)"}});
    if (!indexResponse.ok) throw new Error(`ADP archive HTTP ${indexResponse.status}`);
    const indexHtml = await indexResponse.text();
    const $ = load(indexHtml);
    const links = $("a[href]").toArray().flatMap(anchor => {
      const title=$(anchor).text().trim();
      const href=$(anchor).attr("href");
      if (!title.includes("ADP National Employment Report:") || !href) return [];
      const url=new URL(href,"https://mediacenter.adp.com").toString();
      const date=url.match(/\/(20\d{2}-\d{2}-\d{2})-/)?.[1];
      return date && adpTargetMonth(title,date)===targetMonth ? [{title,url,date}] : [];
    });
    if (links.length) {
      const report=links[0];
      const response=await fetch(report.url,{signal:AbortSignal.timeout(15000),
        headers:{"User-Agent":"Mozilla/5.0 (compatible; macro-economy-tracker/1.0)"}});
      if (!response.ok) throw new Error(`ADP report HTTP ${response.status}`);
      const bytes=Buffer.from(await response.arrayBuffer());
      const parsed=parseAdpIndustryReport(bytes.toString("utf8"));
      if (!parsed) throw new Error("ADP report did not contain the headline and all ten industry values");
      return {releaseDate:report.date,sourceUrl:report.url,sourceSha256:createHash("sha256").update(bytes).digest("hex"),
        ...parsed,body:bytes.toString('utf8')};
    }
    const listedMonths = $("a[href]").toArray().flatMap(anchor => {
      const title=$(anchor).text().trim();
      const href=$(anchor).attr("href");
      const date=href?.match(/\/(20\d{2}-\d{2}-\d{2})-/)?.[1];
      const month=date ? adpTargetMonth(title,date) : null;
      return title.includes("ADP National Employment Report:") && month ? [month] : [];
    });
    if (listedMonths.length && listedMonths.every(month => month < targetMonth)) return null;
  }
  return null;
}

function easternDate(value: string) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit",
  }).formatToParts(new Date(value)).map(part => [part.type,part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

async function captureAdpIndustries(targetMonth: string, releaseAt: string, asOf: Date,updated=false) {
  const cutoff=updated?asOf.toISOString():nfpCutoff(releaseAt,asOf.toISOString());
  const captureDeadline=updated?releaseAt:nfpCutoff(releaseAt);
  const cutoffDate=updated?new Date(Date.parse(easternDate(asOf.toISOString())+'T00:00:00Z')+86400000).toISOString().slice(0,10):easternDate(captureDeadline);
  let row=(await executeSql({sql:`SELECT * FROM nfp_adp_industry_capture
    WHERE period=? AND release_date<? AND captured_at<=?
    ORDER BY captured_at ${updated?'DESC':'ASC'},rowid ${updated?'DESC':'ASC'} LIMIT 1`,args:[targetMonth,cutoffDate,cutoff]})).rows[0];
  if ((!row||updated) && Date.now()<Date.parse(captureDeadline) && Date.now()>=nextAdpAttempt) {
    nextAdpAttempt=Date.now()+3600000;
    try {
      const report=await fetchAdpReport(targetMonth);
      const capturedAt=new Date().toISOString();
      if (report && report.releaseDate<cutoffDate && capturedAt<=captureDeadline) {
        await initializeNfpInputHistory();
        await executeSql({sql:`INSERT OR IGNORE INTO nfp_adp_industry_capture
          (period,release_date,source_url,captured_at,source_sha256,values_json) VALUES (?,?,?,?,?,?)`,
          args:[targetMonth,report.releaseDate,report.sourceUrl,capturedAt,report.sourceSha256,JSON.stringify(report.values)]});
        await executeSql(`CREATE TABLE IF NOT EXISTS nfp_adp_source_documents
          (sha256 TEXT PRIMARY KEY,source_url TEXT NOT NULL,captured_at TEXT NOT NULL,body TEXT NOT NULL)`);
        await executeSql({sql:'INSERT OR IGNORE INTO nfp_adp_source_documents VALUES (?,?,?,?)',
          args:[report.sourceSha256,report.sourceUrl,capturedAt,report.body]});
        await executeSql({sql:`INSERT OR IGNORE INTO nfp_input_history
          (identity_key,metric_id,period_date,value,published_at,captured_at,origin,declared_source,source_url,units,vintage,capture_kind,evidence_status)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)`,args:[`adp:${report.sourceSha256}:${targetMonth}`,'us-adp-change',targetMonth+'-01',
          report.headlineJobs/1000,capturedAt,capturedAt,'official_document','adp',report.sourceUrl,'thousands',
          report.sourceSha256,'official_document','source_extraction_checked_publication_bound']});
        // The monthly headline must also reach the dashboard's main release
        // tables, not just the model-specific input history.
        const { persistRelease }=await import('./db-writer');
        const consensus=(await executeSql({sql:`SELECT consensus_value FROM metric_period_values
          WHERE metric_id='us-adp-change' AND reference_period=?`,args:[targetMonth+'-01']})).rows[0];
        await persistRelease({metricId:'us-adp-change',periodDate:targetMonth+'-01',value:report.headlineJobs/1000,
          releasedAt:capturedAt,expectedValue:consensus?.consensus_value==null?null:Number(consensus.consensus_value),
          supportingDocUrl:report.sourceUrl,notes:`Official ADP monthly headline; first observed at capture time; report date ${report.releaseDate}; sha256 ${report.sourceSha256}`});
      }
    } catch(error) { console.warn("NFP ADP industry capture:",error); }
    row=(await executeSql({sql:`SELECT * FROM nfp_adp_industry_capture
      WHERE period=? AND release_date<? AND captured_at<=?
      ORDER BY captured_at ${updated?'DESC':'ASC'},rowid ${updated?'DESC':'ASC'} LIMIT 1`,args:[targetMonth,cutoffDate,cutoff]})).rows[0];
  }
  if (!row) return null;
  return {period:String(row.period),releaseDate:String(row.release_date),sourceUrl:String(row.source_url),
    capturedAt:String(row.captured_at),sourceSha256:String(row.source_sha256),values:JSON.parse(String(row.values_json)) as Record<string,number>};
}
