import { loadEnvConfig } from '@next/env';
import fs from 'node:fs';
import path from 'node:path';
import runtime from '../nfp_model/results/unified_main_nfp/runtime.json';

loadEnvConfig(process.cwd());

async function main() {
  const { initializeNfpCapture }=await import('../src/ingest/nfp-capture');
  const { refreshNfpDirection,refreshNfpUpdatedForecast }=await import('../src/ingest/nfp-direction');
  const {refreshNfpOutcomeEvaluations}=await import('../src/ingest/nfp-outcome-evaluation');
  const { nfpDirectionReadiness }=await import('../src/lib/nfp-direction-live-model');
  const { getClient,executeSql }=await import('../src/db');
  await initializeNfpCapture();
  const reportPath=path.resolve('data/reports/nfp-live-worker.json');
  fs.mkdirSync(path.dirname(reportPath),{recursive:true});
  const poll=async()=>{
    const readiness=nfpDirectionReadiness();
    let result:unknown,frozenResult:unknown,error:string|null=null;
    try {await refreshNfpOutcomeEvaluations();result=await refreshNfpUpdatedForecast();frozenResult=await refreshNfpDirection();}
    catch(e) {error=e instanceof Error?e.message:String(e);result=null;}
    const captureCounts:Record<string,number>={};
    for(const table of ['nfp_consensus_capture','nfp_sector_capture','nfp_adp_industry_capture','nfp_input_history'])
      captureCounts[table]=Number((await executeSql(`SELECT count(*) AS n FROM ${table}`)).rows[0].n);
    const snapshot=(result as {snapshot?:{inputs:Record<string,number|null>;featureCount:number}}|null)?.snapshot;
    const missingInputs=snapshot?runtime.selected_features.filter(name=>snapshot.inputs[name]==null):runtime.selected_features;
    const verification={ready:false,availableModelInputs:snapshot?.featureCount??0,
      totalModelInputs:runtime.selected_features.length,missingInputs,
      blockers:[...(missingInputs.length?['Required model inputs are missing.']:[]),
        'Stored historical predictor vintages and first-print/consensus history have not been independently verified.',
        'Publication, capture, extraction and unit attestations do not cover the full 56-input model.'],
      consensusSource:'Recorded with its actual provider; ShowMyTrades is not certified equivalent to the historical Investing consensus.'};
    const report={updatedAt:new Date().toISOString(),pid:process.pid,readiness,captureCounts,verification,result,frozenResult,error};
    const temporary=reportPath+'.tmp';
    fs.writeFileSync(temporary,JSON.stringify(report,null,2)+'\n');fs.renameSync(temporary,reportPath);
    console.log(JSON.stringify({updatedAt:report.updatedAt,pid:process.pid,model:readiness.model,
      modelHash:readiness.modelHash,artifactCompatible:readiness.artifactCompatible,
      productionAllowed:readiness.productionAllowed,availableModelInputs:verification.availableModelInputs,
      totalModelInputs:verification.totalModelInputs,captureCounts,error}));
  };
  if(process.env.RUN_ONCE==='1') {try {await poll();} finally {getClient().close();}return;}
  for(;;) {await poll();await new Promise(resolve=>setTimeout(resolve,60_000));}
}
main().catch(error=>{console.error(error instanceof Error?error.message:String(error));process.exitCode=1;});
