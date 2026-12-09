import type { Client } from '@libsql/client';
import { getClient } from '../db';
import type { NfpModelRelease } from '../lib/nfp-live-model';

export const NFP_INPUT_METRICS = [
  'us-nfp','us-adp-change','us-initial-claims','us-continuing-claims',
  'us-jolts-openings','us-jolts-hires','us-jolts-hires-level','us-jolts-quits',
  'us-jolts-quits-level','us-jolts-layoffs','us-jolts-layoffs-level',
  'us-jolts-total-separations-rate','us-jolts-total-separations','us-payrolls-level',
  'us-temp-help','us-private-payrolls','us-avg-workweek','us-ism-manufacturing-pmi',
  'us-ism-services-pmi','us-ism-manufacturing-employment','us-ism-services-employment',
  'us-ism-services-business-activity','us-ism-services-new-orders',
] as const;

/** Database triggers cover every ingester, including direct official-source adapters. */
export async function installNfpInputHistory(db:Client=getClient()) {
  const allowed=NFP_INPUT_METRICS.map(id=>`'${id}'`).join(',');
  const statements:string[]=[`CREATE TABLE IF NOT EXISTS nfp_input_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,identity_key TEXT NOT NULL UNIQUE,
    metric_id TEXT NOT NULL,period_date TEXT NOT NULL,value REAL NOT NULL,
    published_at TEXT,captured_at TEXT NOT NULL,expected_value REAL,
    origin TEXT NOT NULL,declared_source TEXT,source_url TEXT,units TEXT,
    vintage TEXT,capture_kind TEXT NOT NULL,
    evidence_status TEXT NOT NULL DEFAULT 'capture_only_unverified')`,
    'CREATE INDEX IF NOT EXISTS nfp_input_history_cutoff_idx ON nfp_input_history(metric_id,captured_at,published_at)'];
  for(const table of ['observations','releases'] as const) {
    const period=table==='observations'?'date':'period_date';
    const expression=(prefix:string,kind:string,from='')=>{
      const col=(name:string)=>prefix+name;
      const expected=table==='releases'?col('expected_value'):'NULL';
      const vintage=table==='observations'?col('vintage_date'):col('released_at');
      const sourceUrl=table==='releases'?`coalesce(${col('supporting_doc_url')},m.official_url)`:'m.official_url';
      return `INSERT OR IGNORE INTO nfp_input_history
        (identity_key,metric_id,period_date,value,published_at,captured_at,expected_value,
         origin,declared_source,source_url,units,vintage,capture_kind)
        SELECT json_array('${table}',${col('metric_id')},${col(period)},${col('value')},${col('released_at')},${vintage},${expected}),
          ${col('metric_id')},${col(period)},${col('value')},${col('released_at')},
          strftime('%Y-%m-%dT%H:%M:%fZ','now'),${expected},'${table}',m.source,${sourceUrl},m.unit,${vintage},'${kind}'
        ${from || 'FROM metrics m'}
        WHERE ${col('metric_id')} IN (${allowed}) AND ${col('value')} IS NOT NULL
        AND m.id=${col('metric_id')}`;
    };
    for(const action of ['INSERT','UPDATE']) {
      statements.push(`DROP TRIGGER IF EXISTS nfp_history_${table}_${action}`);
      statements.push(`CREATE TRIGGER nfp_history_${table}_${action} AFTER ${action} ON ${table}
       WHEN NEW.metric_id IN (${allowed}) BEGIN ${expression('NEW.','ingest')}; END`);
    }
    statements.push(expression('o.','bootstrap',`FROM ${table} o JOIN metrics m ON m.id=o.metric_id`));
  }
  // Trigger installation and historical backfill commit together.
  await db.batch(statements,'write');
}

let initialized:Promise<void>|undefined;
export function initializeNfpInputHistory() {
  return initialized??=installNfpInputHistory().catch(error=>{initialized=undefined;throw error;});
}

/** Unknown/naive publication times are archived but never admitted to inference. */
export async function readNfpInputHistory(cutoff:string,db:Client=getClient()):Promise<NfpModelRelease[]> {
  if(!/(Z|[+-]\d{2}:\d{2})$/.test(cutoff)||!Number.isFinite(Date.parse(cutoff)))
    throw new Error('NFP history requires a timezone-aware cutoff');
  const rows=(await db.execute({sql:`SELECT * FROM nfp_input_history
    WHERE julianday(captured_at)<=julianday(?) AND julianday(published_at)<=julianday(?)
    ORDER BY julianday(published_at),julianday(captured_at),id`,args:[cutoff,cutoff]})).rows;
  const valid=rows.filter(row=>typeof row.published_at==='string'
    && /(Z|[+-]\d{2}:\d{2})$/.test(row.published_at)&&Number.isFinite(Number(row.value)));
  // Explicit release records outrank reconstructed observations for the same period.
  const explicit=new Set(valid.filter(row=>row.origin==='releases'||row.origin==='official_document').map(row=>`${row.metric_id}:${row.period_date}`));
  const paired=new Set(valid.filter(row=>row.origin==='historical_consensus_archive').map(row=>`${row.metric_id}:${row.period_date}`));
  return valid.filter(row=>paired.has(`${row.metric_id}:${row.period_date}`)
    ?row.origin==='historical_consensus_archive'
    :row.origin==='releases'||row.origin==='official_document'||!explicit.has(`${row.metric_id}:${row.period_date}`))
    .map(row=>({metricId:String(row.metric_id),periodDate:String(row.period_date),
      releasedAt:String(row.published_at),value:Number(row.value),
      expectedValue:row.expected_value==null?null:Number(row.expected_value),
      capturedAt:String(row.captured_at),sourceUrl:row.source_url==null?null:String(row.source_url),
      evidenceStatus:String(row.evidence_status),historyId:Number(row.id)}));
}
