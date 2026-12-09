import { loadEnvConfig } from '@next/env';
import fs from 'node:fs';
loadEnvConfig(process.cwd());

async function main() {
 const { ensureSchema }=await import('../src/ingest/pipeline');
 const { getClient,executeSql }=await import('../src/db');
 try {
  await ensureSchema();
  const ambiguous=(await executeSql(`SELECT c.id,c.metric_id,c.source,c.period_date,c.released_at
   FROM calendar_events c JOIN metrics m ON m.id=c.metric_id WHERE m.frequency='weekly'
    AND c.period_label GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]' AND c.period_date=c.period_label||'-01'
    AND julianday(c.released_at)>julianday('now')`)).rows;
  fs.mkdirSync('data/reports/main-release-lifecycle',{recursive:true});
  fs.writeFileSync('data/reports/main-release-lifecycle/ambiguous-weekly-before.json',JSON.stringify(ambiguous,null,2));
  for(const row of ambiguous) await getClient().batch([
   {sql:`UPDATE metric_period_values SET consensus_value=NULL,consensus_source=NULL,consensus_captured_at=NULL
     WHERE metric_id=? AND reference_period=? AND consensus_source=?
      AND first_release_value IS NULL AND final_revision_value IS NULL`,args:[row.metric_id,row.period_date,row.source]},
   {sql:`UPDATE metric_event_consensus_history SET reference_period=NULL
     WHERE metric_id=? AND release_at=? AND source=? AND reference_period=?`,args:[row.metric_id,row.released_at,row.source,row.period_date]},
   {sql:'UPDATE calendar_events SET period_date=NULL WHERE id=? AND period_date=?',args:[row.id,row.period_date]},
  ],'write');
  const summary={installedAt:new Date().toISOString(),
   summaryRows:Number((await executeSql('SELECT count(*) AS n FROM metric_period_values')).rows[0].n),
   consensusSnapshots:Number((await executeSql('SELECT count(*) AS n FROM metric_consensus_history')).rows[0].n),
   eventForecastSnapshots:Number((await executeSql('SELECT count(*) AS n FROM metric_event_consensus_history')).rows[0].n),
   ambiguousWeeklyRowsUnbound:ambiguous.length,
   unresolvedReferencePeriods:Number((await executeSql('SELECT count(*) AS n FROM unresolved_consensus_periods')).rows[0].n),
   pendingNfp:(await executeSql("SELECT * FROM metric_period_values WHERE metric_id='us-nfp' AND reference_period='2026-11-01'")).rows,
   scope:'Consensus mirrored with units and capture time; first prints frozen; first chronological revision and full vintage history retained. Unpublished or ambiguous entries stay empty.'};
  fs.mkdirSync('data/reports/main-release-lifecycle',{recursive:true});
  fs.writeFileSync('data/reports/main-release-lifecycle/install-report.json',JSON.stringify(summary,null,2));
  console.log(JSON.stringify(summary,null,2));
 } finally {getClient().close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
