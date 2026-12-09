// In-process TypeScript loader avoids child-process restrictions in Windows sandboxes.
const fs=require('node:fs');
const ts=require('typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{
  compilerOptions:{target:ts.ScriptTarget.ES2017,module:ts.ModuleKind.CommonJS,esModuleInterop:true,resolveJsonModule:true},
}).outputText,filename);
require('../src/lib/nfp-full-corrections.test.ts');
require('../src/lib/nfp-direction-live-model.test.ts');
require('../src/lib/nfp-live-model.test.ts');

const {applyFullNfpCorrections}=require('../src/lib/nfp-full-corrections.ts');
const inputs=require('../nfp_model/results/full_direction_replay_inputs.json');
const registry=require('../nfp_model/results/active_nfp_direction_model.json');
const results=inputs.map(row=>{
  const result=applyFullNfpCorrections({targetMonth:row.month,releaseAt:row.releaseDate+'T13:30:00Z',
    asOf:row.releaseDate+'T00:00:00Z',baseScore:row.baseScore,features:row.features,adp:row.adp});
  return {month:row.month,actual:row.actual,predicted:result.direction,correct:result.direction===row.actual,
    matches_saved_call:result.direction===row.expected.fixed,...result.stages};
});
const report={model:registry.selected_candidate,hash:registry.selected_candidate_artifact_sha256,
  releases:results.length,correct:results.filter(r=>r.correct).length,
  accuracy:results.filter(r=>r.correct).length/results.length,
  all_saved_calls_match:results.every(r=>r.matches_saved_call),
  scope:'Shared correction code on original archived chronological LightGBM scores and conditional feature vintages; not a live-data-extraction replay or untouched test.',results};
fs.writeFileSync('nfp_model/results/full_direction_parity.json',JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({releases:report.releases,correct:report.correct,accuracy:report.accuracy,
  all_saved_calls_match:report.all_saved_calls_match}));
