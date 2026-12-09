import { loadEnvConfig } from '@next/env';
import fs from 'node:fs';
loadEnvConfig(process.cwd());

async function main() {
 const { executeSql,getClient }=await import('../src/db');
 const { forecastNfpDirectionForRelease }=await import('../src/lib/nfp-direction-live-model');
 try {
  const row=(await executeSql("SELECT target_month,release_at,inputs_json FROM nfp_direction_runs WHERE feature_count>=50 ORDER BY id DESC LIMIT 1")).rows[0];
  if(!row)throw new Error('No backfilled 50-input snapshot available');
  const stored=JSON.parse(String(row.inputs_json));
  const asOf='2026-12-02T16:00:00Z';
  const sectors=['natural_resources_mining','construction','manufacturing','trade_transportation_utilities','information',
   'financial_activities','professional_business_services','education_health_services','leisure_hospitality','other_services'];
  const snapshot=forecastNfpDirectionForRelease({targetMonth:String(row.target_month),releaseAt:String(row.release_at),asOf,
   releases:[...stored.releases,{metricId:'us-adp-change',periodDate:'2026-11-01',releasedAt:'2026-12-02T13:15:00Z',value:90}],
   calendarEvents:stored.calendarEvents,adpIndustry:{period:'2026-11',releaseDate:'2026-12-02',
    capturedAt:'2026-12-02T15:00:00Z',sourceUrl:'https://example.invalid/simulated-adp',sourceSha256:'a'.repeat(64),
    values:Object.fromEntries(sectors.map(name=>[name,9000]))}});
  if(snapshot.status!=='experimental'||snapshot.directionCall==null)throw new Error('Next-release simulation remains blocked');
  const report={simulationOnly:true,wroteForecastToDatabase:false,inputCount:snapshot.featureCount,
   inputTotal:snapshot.featureTotal,callGenerated:snapshot.directionCall!=null,
   realPendingInput:'Actual monthly ADP headline and ten-industry release',
   note:'Synthetic ADP fixture is used only in memory; this is not the next real forecast.'};
  fs.writeFileSync('data/reports/nfp-official-backfill/next-release-simulation.json',JSON.stringify(report,null,2));
  console.log(report);
 } finally {getClient().close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
