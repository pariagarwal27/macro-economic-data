// Keep model numbers inside JSON strings so bundlers cannot reprint them with
// different floating-point rounding. No model values or registry hashes change.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../nfp_model/results');
for(const name of ['full_direction_corrections.json','adp_breadth_override.json','unified_main_nfp/runtime.json','nfp-numeric-runtime.json']){
 const source=fs.readFileSync(path.join(root,name),'utf8');
 const target=path.join(root,'runtime-text',path.basename(name)==='runtime.json'?'base-runtime.json':path.basename(name));
 fs.mkdirSync(path.dirname(target),{recursive:true});
 fs.writeFileSync(target,JSON.stringify({source:name,sha256:crypto.createHash('sha256').update(source).digest('hex'),json:source})+'\n');
}
