import { createHash } from 'node:crypto';
import contract from '../../nfp_model/contracts/compact-v1.json';

export type NfpOrigin = {target_month:string; release_at:string; as_of:string; schedule_id:string;
  schedule_announced_at?:string;schedule_captured_at?:string};
export type NfpEvidence = {
  feature:string; value:number; units:string; reference_month:string; target_month?:string;
  published_at:string; captured_at:string; source_url:string; source_sha256:string; vintage:string;
  verification?: {verifier:string; operator:string; verified_at:string; check_results:Record<string,boolean>; binding:Record<string,unknown>} | null;
};
const specs:Record<string,{units:string;minAge:number;maxAge:number}> = contract.features;
const features = [...Object.keys(specs), ...Object.keys(contract.derived)];

function timestamp(value:string) {
  if (typeof value !== 'string' || !/(Z|[+-]\d{2}:\d{2})$/.test(value) || !Number.isFinite(Date.parse(value))) {
    throw new Error('Timezone-aware timestamp required');
  }
  return Date.parse(value);
}

export function nfpCutoff(releaseAt:string, asOf?:string) {
  const release = timestamp(releaseAt);
  const format = new Intl.DateTimeFormat('en-CA', {timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'});
  const parts = Object.fromEntries(format.formatToParts(new Date(release)).map(p=>[p.type,p.value]));
  const prior = new Date(Date.UTC(Number(parts.year), Number(parts.month)-1, Number(parts.day)-1));
  const noon = prior.getTime()+12*3600000;
  const localHour = Number(new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',hour:'numeric',hourCycle:'h23'}).format(new Date(noon)));
  const cutoff = prior.getTime()+(20-(localHour-12))*3600000;
  return new Date(asOf == null ? cutoff : Math.min(cutoff,timestamp(asOf))).toISOString();
}

function monthAge(target:string, reference:string) {
  if (![target,reference].every(v=>/^\d{4}-(0[1-9]|1[0-2])$/.test(v))) throw new Error('Explicit YYYY-MM reference and target required');
  const ordinal = (m:string) => Number(m.slice(0,4))*12+Number(m.slice(5));
  return ordinal(target)-ordinal(reference);
}

export function buildNfpInputSnapshot(origin:NfpOrigin, observations:readonly NfpEvidence[], mode:'verified'|'conditional'='verified') {
  if (!['verified','conditional'].includes(mode)) throw new Error('Unknown evidence mode');
  if (timestamp(origin.as_of)>=timestamp(origin.release_at)) throw new Error('Forecast generation is closed at release');
  monthAge(origin.target_month,origin.target_month);
  if (!origin.schedule_id) throw new Error('Explicit schedule version required');
  const cutoff = nfpCutoff(origin.release_at,origin.as_of);
  const boundary = Date.parse(cutoff);
  if (mode==='verified') {
    const announced=timestamp(origin.schedule_announced_at!),captured=timestamp(origin.schedule_captured_at!);
    if (announced>captured || captured>boundary) throw new Error('Schedule evidence is late or inconsistent');
  }
  const values:Record<string,number|null> = Object.fromEntries(features.map(f=>[f,null]));
  const ages:Record<string,number> = {};
  const chosen:Record<string,[string,number,number]> = {};
  const exclusions:Array<{feature:string;reason:string}> = [];
  for (const obs of observations) {
    try {
      const spec = specs[obs.feature];
      if (!spec) throw new Error('unknown-feature');
      if (typeof obs.value !== 'number' || !Number.isFinite(obs.value)) throw new Error('nonfinite-value');
      const age = monthAge(origin.target_month,obs.reference_month);
      if (age<spec.minAge || age>spec.maxAge) throw new Error('wrong-reference-period');
      if (obs.target_month && obs.target_month!==origin.target_month) throw new Error('wrong-target');
      const published=timestamp(obs.published_at), captured=timestamp(obs.captured_at);
      if (published>captured || published>boundary || captured>boundary) throw new Error('late-evidence');
      if (!/^https?:\/\//.test(obs.source_url)) throw new Error('missing-source');
      if (!/^[0-9a-f]{64}$/.test(obs.source_sha256) || !obs.vintage) throw new Error('missing-provenance');
      let value=obs.value;
      if (obs.units==='jobs' && spec.units==='thousands') value/=1000;
      else if (obs.units!==spec.units) throw new Error('wrong-units');
      if (mode==='verified') {
        const verification=obs.verification;
        if (!verification || !Object.hasOwn(contract.verifiers,verification.verifier) || !verification.operator) throw new Error('unregistered-verifier');
        if (!contract.requiredVerificationChecks.every(c=>verification.check_results[c]===true)) throw new Error('unverified-extraction');
        if (contract.attestationBindingFields.some(k=>verification.binding[k]!==obs[k as keyof NfpEvidence])) throw new Error('attestation-binding-mismatch');
        const verified=timestamp(verification.verified_at);
        if (verified<captured || verified>boundary) throw new Error('late-verification');
      }
      const rank:[string,number,number]=[obs.reference_month,published,captured];
      if (chosen[obs.feature] && chosen[obs.feature][0]===rank[0] && chosen[obs.feature][1]===rank[1] && values[obs.feature]!==value) throw new Error('Conflicting observations at same publication time');
      if (!chosen[obs.feature] || rank[0]>chosen[obs.feature][0] || (rank[0]===chosen[obs.feature][0] && (rank[1]>chosen[obs.feature][1] || (rank[1]===chosen[obs.feature][1] && rank[2]>chosen[obs.feature][2])))) {
        values[obs.feature]=value; ages[obs.feature]=age; chosen[obs.feature]=rank;
      }
    } catch (error) {
      if (error instanceof Error && error.message.startsWith('Conflicting')) throw error;
      exclusions.push({feature:obs.feature,reason:error instanceof Error?error.message:String(error)});
    }
  }
  for (const [feature,[left,right]] of Object.entries(contract.derived)) {
    if (values[left]!=null && values[right]!=null) values[feature]=values[left]!-values[right]!;
  }
  const coverage=Object.values(values).filter(v=>v!=null).length/features.length;
  const model_values={...values,...Object.fromEntries(Object.keys(specs).map(f=>[`${f}_age`,ages[f]??null]))};
  const safe=(value:unknown):unknown=>{
    if(typeof value==='number'&&!Number.isFinite(value))return null;
    if(Array.isArray(value))return value.map(safe);
    if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,safe(v)]));
    return value;
  };
  const identity=safe({contract:contract.version,...origin,cutoff,mode,values,model_values,ages,observations}) as {
    contract:string;target_month:string;release_at:string;as_of:string;schedule_id:string;cutoff:string;
    mode:'verified'|'conditional';values:Record<string,number|null>;model_values:Record<string,number|null>;
    ages:Record<string,number>;observations:unknown[];schedule_announced_at?:string;schedule_captured_at?:string;
  };
  return {...identity,coverage,exclusions,ready:mode==='verified' && values.current_consensus!=null && coverage>=contract.minimumCoverage,
    snapshot_id:createHash('sha256').update(JSON.stringify(identity)).digest('hex')};
}
