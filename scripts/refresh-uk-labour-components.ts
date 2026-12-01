import {loadEnvConfig} from "@next/env";
import {UK_LABOUR_COMPONENT_IDS} from "../src/ingest/uk-labour-refresh";
loadEnvConfig(process.cwd());
async function main(){const {runIngest}=await import("../src/ingest/pipeline"); const result=await runIngest("refresh",{metricIds:UK_LABOUR_COMPONENT_IDS}); console.log("UK_LABOUR_RESULT",JSON.stringify(result)); if(result.failures.length) process.exitCode=1;}
main().catch(e=>{console.error(e);process.exitCode=1});
