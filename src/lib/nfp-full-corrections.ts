import {frozenCorrections as artifact,frozenAdp as adpModel} from './nfp-frozen-artifacts';
import { nfpCutoff } from './nfp-input-contract';

type Values = Readonly<Record<string,number|null|undefined>>;
type Call = 'Beat'|'Miss';
const sigmoid=(x:number)=>1/(1+Math.exp(-x));
function quantile(values:number[],q:number) {
  const a=[...values].sort((x,y)=>x-y),p=(a.length-1)*q,i=Math.floor(p);
  return a.length ? a[i]+(a[Math.min(i+1,a.length-1)]-a[i])*(p-i) : NaN;
}
const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);

/** Shared by the live worker and historical parity replay. No current outcome is accepted. */
export function applyFullNfpCorrections(input:{targetMonth:string;releaseAt:string;asOf:string;
  baseScore:number;features:Values;adp:readonly (number|null)[]|null;recentBeatRate?:number|null}) {
  const cutoff=nfpCutoff(input.releaseAt,input.asOf);
  const history=artifact.history.filter(r=>r.month<input.targetMonth
    && Date.parse(r.releaseDate+'T23:59:00Z')<Date.parse(cutoff)).slice(-120);
  if(history.length<60) throw new Error('Full NFP correction needs at least 60 earlier outcomes');
  const distances=history.map((r,index)=>{
    const parts=artifact.analogFeatures.map(feature=>{
      const spread=quantile(history.map(h=>(h.features as Values)[feature]).filter(finite),.75)
        -quantile(history.map(h=>(h.features as Values)[feature]).filter(finite),.25);
      const value=(r.features as Values)[feature],current=input.features[feature];
      return !finite(value)||!finite(current)||!finite(spread)||spread===0 ? 1 : Math.min(4,Math.abs((value-current)/spread));
    });
    return {index,distance:parts.reduce((a,b)=>a+b,0)/parts.length};
  }).sort((a,b)=>a.distance-b.distance||a.index-b.index);
  const neighbors=distances.slice(0,Math.max(5,Math.round(Math.sqrt(history.length))));
  const votes=neighbors.filter(n=>!history[n.index].beat).length;
  const base:Call=input.baseScore>=.5?'Beat':'Miss';
  const prior=artifact.pairedHistory.filter(r=>r.month<input.targetMonth
    && Date.parse(r.releaseDate+'T23:59:00Z')<Date.parse(cutoff));
  const beats=prior.filter(r=>r.baseBeat),bucket=beats.filter(r=>r.votes===votes);
  const rate=(beats.filter(r=>!r.beat).length+1)/(beats.length+2);
  const risk=(bucket.filter(r=>!r.beat).length+4*rate)/(bucket.length+4);
  const rolling:Call=base==='Beat'&&bucket.length>=4&&risk>.5?'Miss':base;
  let filtered=rolling;
  const claims=artifact.claims;
  const claimsValues=artifact.analogFeatures.slice(-2).map(f=>input.features[f]);
  // Comparing log odds to the neutral log odds cancels the intercept and center.
  if(rolling!==base&&claimsValues.every(finite)) {
    const difference=claimsValues.reduce((s,v,i)=>s+v!*claims.coefficients[i]/claims.scale[i],0);
    if(difference<=0) filtered=base;
  }
  const agreement=rolling===base;
  const date=input.releaseAt.slice(0,10);
  const state=date>artifact.trainingEnd ? artifact.states.at(-1)!
    : [...artifact.states].reverse().find(s=>s.before!=='future'&&s.before<=date);
  let probability=input.baseScore,corrected=filtered;
  if(agreement&&state?.agreement) {
    const model=state.agreement;
    const values=artifact.agreementFeatures.map(f=>f==='votes'?votes:input.features[f]);
    const z=values.map((v,i)=>Math.max(-3,Math.min(3,((finite(v)?v:model.center[i])-model.center[i])/model.scale[i])));
    const p=Math.min(.999,Math.max(.001,input.baseScore));
    probability=sigmoid(Math.log(p/(1-p))+model.coefficients[0]+z.reduce((s,v,i)=>s+v*model.coefficients[i+1],0));
    corrected=probability>=.5?'Beat':'Miss';
  }
  let majority_call=corrected;
  const recent=history.slice(-12);
  const recentBeatRate=input.recentBeatRate??(recent.length===12?recent.filter(r=>r.beat).length/12:null);
  if(agreement&&filtered===corrected&&recentBeatRate!=null) {
    if(recentBeatRate>=2/3) majority_call='Beat';
    else if(recentBeatRate<=1/3) majority_call='Miss';
  }
  let fixed=majority_call,adpMissProbability:number|null=null;
  if(input.targetMonth>=artifact.adpStartMonth&&input.adp?.length===3&&input.adp.every(finite)) {
    adpMissProbability=sigmoid(adpModel.intercept+input.adp.reduce((s,v,i)=>s+
      (v!-adpModel.scaler_center[i])/adpModel.scaler_scale[i]*adpModel.coefficients[i],0));
    if(majority_call==='Beat'&&adpMissProbability>=adpModel.miss_probability_threshold) fixed='Miss';
  }
  return {direction:fixed,votes,recentBeatRate,adpMissProbability,
    stages:{rolling,filtered,corrected,majority_call,fixed},
    baseScore:input.baseScore,agreementBeatProbability:probability,
    correctionApplied:fixed!==base,trainingEnd:artifact.trainingEnd};
}
