const fs=require('node:fs'),ts=require('typescript');
const Module=require('node:module'),path=require('node:path'),resolve=Module._resolveFilename;
Module._resolveFilename=function(request,...args){return resolve.call(this,request.startsWith('@/')?path.resolve(__dirname,'../src',request.slice(2)):request,...args)};
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{
 compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS,esModuleInterop:true,resolveJsonModule:true,jsx:ts.JsxEmit.ReactJSX},
}).outputText,filename);
require.extensions['.tsx']=require.extensions['.ts'];
require('../src/lib/nfp-calendar-prediction.test.ts');
require('../src/components/NfpPredictionRow.test.tsx');
require('../src/lib/nfp-ism-source.test.ts');
require('../src/ingest/nfp-official-document.test.ts');
require('../src/lib/nfp-forecast-quality.test.ts');
