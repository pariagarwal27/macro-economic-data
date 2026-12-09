import type { Client } from '@libsql/client';
import { INVESTING_TO_CATALOG_SCALE } from '../catalog/investing-map';

/** Keep the dashboard's main period rows synchronized independently of collector code paths. */
export async function ensureReleaseLifecycle(client:Client) {
 const columns=(await client.execute('PRAGMA table_info(calendar_events)')).rows.map(r=>String(r.name));
 const statements:string[]=[`CREATE TABLE IF NOT EXISTS metric_event_consensus_history (
   id INTEGER PRIMARY KEY AUTOINCREMENT,metric_id TEXT NOT NULL,reference_period TEXT,
   release_at TEXT NOT NULL,value REAL NOT NULL,source TEXT NOT NULL,imported_at TEXT NOT NULL,captured_at TEXT NOT NULL,
   UNIQUE(metric_id,release_at,source,imported_at,value))`];
 for(const name of ['mirror_calendar_consensus_v1_INSERT','mirror_calendar_consensus_v1_UPDATE',
  'archive_event_consensus_v1_INSERT','archive_event_consensus_v1_UPDATE',
  'normalize_calendar_period_v1_INSERT','normalize_calendar_period_v1_UPDATE',
  'mirror_release_lifecycle_v1_insert','mirror_release_lifecycle_v1_update'])
  statements.push(`DROP TRIGGER IF EXISTS ${name}`);
 if(columns.includes('period_date')) {
  let ambiguousWeekly='0';
  if(columns.includes('period_label')) {
   const metricColumns=(await client.execute('PRAGMA table_info(metrics)')).rows.map(r=>String(r.name));
   if(metricColumns.includes('frequency')) {
    ambiguousWeekly=`COALESCE((NEW.period_label GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
      AND NEW.period_date=NEW.period_label||'-01'
      AND EXISTS (SELECT 1 FROM metrics WHERE id=NEW.metric_id AND frequency='weekly')),0)`;
    for(const action of ['INSERT','UPDATE']) statements.push(`CREATE TRIGGER IF NOT EXISTS normalize_calendar_period_v1_${action}
     AFTER ${action} ON calendar_events WHEN NEW.period_date IS NULL AND NEW.source='showmytrades'
      AND NEW.period_label GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
      AND date(NEW.period_label||'-01') IS NOT NULL
      AND EXISTS (SELECT 1 FROM metrics WHERE id=NEW.metric_id AND frequency IN ('monthly','quarterly'))
     BEGIN UPDATE calendar_events SET period_date=NEW.period_label||'-01' WHERE id=NEW.id; END`);
   }
  }
  const scale=`CASE NEW.metric_id ${Object.entries(INVESTING_TO_CATALOG_SCALE)
   .filter(([id])=>!['us-initial-claims','us-continuing-claims'].includes(id))
   .map(([id,factor])=>`WHEN '${id}' THEN ${factor}`).join(' ')} ELSE 1 END`;
  const period="CASE WHEN length(NEW.period_date)=7 THEN NEW.period_date||'-01' ELSE NEW.period_date END";
  const eligibleEvent=`NEW.source IN ('investing','showmytrades') AND NEW.metric_id IS NOT NULL
   AND NEW.forecast IS NOT NULL AND NEW.actual IS NULL
   AND typeof(NEW.forecast) IN ('integer','real') AND abs(NEW.forecast)<1e300
   AND julianday(NEW.released_at)>julianday('now')
   AND julianday(NEW.imported_at)<=julianday('now','+1 second')
   AND EXISTS (SELECT 1 FROM metrics WHERE id=NEW.metric_id)`;
  const eligible=`${eligibleEvent} AND date(${period})=${period} AND length(${period})=10 AND NOT ${ambiguousWeekly}`;
  statements.push(`CREATE TABLE IF NOT EXISTS metric_event_consensus_history (
   id INTEGER PRIMARY KEY AUTOINCREMENT,metric_id TEXT NOT NULL,reference_period TEXT,
   release_at TEXT NOT NULL,value REAL NOT NULL,source TEXT NOT NULL,imported_at TEXT NOT NULL,captured_at TEXT NOT NULL,
   UNIQUE(metric_id,release_at,source,imported_at,value))`);
  for(const action of ['INSERT','UPDATE']) statements.push(`CREATE TRIGGER IF NOT EXISTS archive_event_consensus_v1_${action}
   AFTER ${action} ON calendar_events WHEN ${eligibleEvent} BEGIN
    INSERT INTO metric_event_consensus_history(metric_id,reference_period,release_at,value,source,imported_at,captured_at)
     VALUES(NEW.metric_id,CASE WHEN date(${period})=${period} AND NOT ${ambiguousWeekly} THEN ${period} END,NEW.released_at,
      NEW.forecast*(${scale}),NEW.source,NEW.imported_at,strftime('%Y-%m-%dT%H:%M:%fZ','now'))
     ON CONFLICT(metric_id,release_at,source,imported_at,value) DO UPDATE SET
      reference_period=COALESCE(metric_event_consensus_history.reference_period,excluded.reference_period);
   END`);
  statements.push(`CREATE TABLE IF NOT EXISTS metric_consensus_history (
   id INTEGER PRIMARY KEY AUTOINCREMENT,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
   release_at TEXT NOT NULL,value REAL NOT NULL,source TEXT NOT NULL,imported_at TEXT NOT NULL,captured_at TEXT NOT NULL,
   UNIQUE(metric_id,reference_period,release_at,source,imported_at,value))`);
  for(const action of ['INSERT','UPDATE']) statements.push(`CREATE TRIGGER IF NOT EXISTS mirror_calendar_consensus_v1_${action}
   AFTER ${action} ON calendar_events WHEN ${eligible} BEGIN
    INSERT OR IGNORE INTO metric_consensus_history(metric_id,reference_period,release_at,value,source,imported_at,captured_at)
     VALUES(NEW.metric_id,${period},NEW.released_at,NEW.forecast*(${scale}),NEW.source,NEW.imported_at,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
    INSERT INTO metric_period_values(metric_id,reference_period,consensus_value,consensus_source,consensus_captured_at)
     VALUES(NEW.metric_id,${period},NEW.forecast*(${scale}),NEW.source,strftime('%Y-%m-%dT%H:%M:%fZ','now'))
     ON CONFLICT(metric_id,reference_period) DO UPDATE SET consensus_value=excluded.consensus_value,
      consensus_source=excluded.consensus_source,consensus_captured_at=excluded.consensus_captured_at
     WHERE metric_period_values.first_release_value IS NULL
      AND (metric_period_values.consensus_captured_at IS NULL OR
       julianday(metric_period_values.consensus_captured_at)<=julianday(excluded.consensus_captured_at));
   END`);
  // The view makes missing source reference periods visible without guessing them.
  statements.push('DROP VIEW IF EXISTS unresolved_consensus_periods');
  statements.push(`CREATE VIEW unresolved_consensus_periods AS
   SELECT id,metric_id,source,released_at,period_date,forecast,imported_at FROM calendar_events
    WHERE metric_id IS NOT NULL AND forecast IS NOT NULL AND actual IS NULL
    AND (period_date IS NULL OR date(CASE WHEN length(period_date)=7 THEN period_date||'-01' ELSE period_date END) IS NULL
      OR date(CASE WHEN length(period_date)=7 THEN period_date||'-01' ELSE period_date END)
       <>CASE WHEN length(period_date)=7 THEN period_date||'-01' ELSE period_date END
      OR ${ambiguousWeekly.replace(/NEW\./g,'calendar_events.')})`);
  const outer=(value:string)=>value.replace(/NEW\./g,'calendar_events.');
  statements.push(`UPDATE calendar_events SET forecast=forecast WHERE ${outer(eligibleEvent)}
   AND NOT EXISTS (SELECT 1 FROM metric_event_consensus_history h WHERE h.metric_id=calendar_events.metric_id
    AND h.release_at=calendar_events.released_at AND h.source=calendar_events.source
    AND h.imported_at=calendar_events.imported_at AND h.value=calendar_events.forecast*(${outer(scale)}))`);
  statements.push(`UPDATE calendar_events SET forecast=forecast WHERE ${outer(eligible)}
   AND NOT EXISTS (SELECT 1 FROM metric_consensus_history h WHERE h.metric_id=calendar_events.metric_id
    AND h.reference_period=${outer(period)} AND h.release_at=calendar_events.released_at
    AND h.source=calendar_events.source AND h.imported_at=calendar_events.imported_at
    AND h.value=calendar_events.forecast*(${outer(scale)}))`);
  if(columns.includes('period_label')) statements.push(`UPDATE calendar_events SET period_label=period_label
   WHERE source='showmytrades' AND period_date IS NULL AND period_label IS NOT NULL`);
 }
 for(const action of ['INSERT','UPDATE OF value,expected_value']) {
  const name=action==='INSERT'?'insert':'update';
  statements.push(`CREATE TRIGGER IF NOT EXISTS mirror_release_lifecycle_v1_${name}
   AFTER ${action} ON releases BEGIN
    INSERT INTO metric_period_values(metric_id,reference_period,consensus_value,consensus_source,consensus_captured_at)
     SELECT NEW.metric_id,NEW.period_date,h.value,h.source,h.captured_at FROM metric_event_consensus_history h
      WHERE h.metric_id=NEW.metric_id AND (h.reference_period IS NULL OR h.reference_period=NEW.period_date)
       AND julianday(h.release_at)=julianday(NEW.released_at) AND julianday(h.captured_at)<=julianday(h.release_at)
      ORDER BY h.captured_at DESC,h.id DESC LIMIT 1
     ON CONFLICT(metric_id,reference_period) DO UPDATE SET
      consensus_value=COALESCE(metric_period_values.consensus_value,excluded.consensus_value),
      consensus_source=COALESCE(metric_period_values.consensus_source,excluded.consensus_source),
      consensus_captured_at=COALESCE(metric_period_values.consensus_captured_at,excluded.consensus_captured_at);
    UPDATE metric_period_values SET
      consensus_captured_at=CASE WHEN consensus_value IS NOT NULL AND consensus_captured_at IS NULL
       THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE consensus_captured_at END
     WHERE metric_id=NEW.metric_id AND reference_period=NEW.period_date;
    INSERT OR IGNORE INTO metric_release_vintages(metric_id,reference_period,vintage_at,source,source_url,value,original_value,is_first_release)
     SELECT NEW.metric_id,NEW.period_date,NEW.released_at,'official-release-record',NEW.supporting_doc_url,
      NEW.value,CAST(NEW.value AS TEXT),0 FROM metric_period_values p
     WHERE p.metric_id=NEW.metric_id AND p.reference_period=NEW.period_date
      AND NEW.period_date>='2001-01-01' AND p.first_release_at IS NOT NULL
      AND julianday(NEW.released_at)>julianday(p.first_release_at);
    UPDATE metric_period_values SET revision_1_value=NEW.value,revision_1_at=NEW.released_at
     WHERE metric_id=NEW.metric_id AND reference_period=NEW.period_date AND first_release_value IS NOT NULL
      AND julianday(NEW.released_at)>julianday(first_release_at)
      AND (revision_1_at IS NULL OR julianday(NEW.released_at)<julianday(revision_1_at));
    UPDATE metric_period_values SET
      revision_1_value=CASE WHEN revision_1_at IS NULL THEN NEW.value ELSE revision_1_value END,
      revision_1_at=COALESCE(revision_1_at,NEW.released_at),
      final_revision_value=NEW.value,revised_released_at=NEW.released_at,
      revised_vintage_date=NEW.released_at
     WHERE metric_id=NEW.metric_id AND reference_period=NEW.period_date
      AND first_release_value IS NOT NULL AND julianday(NEW.released_at)>julianday(first_release_at)
      AND (revised_released_at IS NULL OR julianday(NEW.released_at)>=julianday(revised_released_at));
   END`);
 }
 if(statements.length)await client.batch(statements,'write');
}
