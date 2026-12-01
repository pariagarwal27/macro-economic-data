import contract from '../../nfp_model/contracts/compact-v1.json';
import { buildNfpInputSnapshot, type NfpEvidence, type NfpOrigin } from './nfp-input-contract';

type TreeNode = {leaf_value?:number;split_feature?:number;threshold?:number|string;left_child?:TreeNode;right_child?:TreeNode};
export type CompactNfpArtifact = {
  schema_version:number; contract:string; features:string[]; candidate:{kind:string;name:string};
  medians:number[]; threshold:number; training_end:string; status:string;
  mean?:number[];scale?:number[];coefficients?:number[];intercept?:number;
  trees?:Array<{tree_structure:TreeNode}>; residual_scale?:number|null;
};

function walk(node:TreeNode, values:number[]):number {
  if (node.leaf_value!=null) return node.leaf_value;
  if (node.split_feature==null || !node.left_child || !node.right_child) throw new Error('Invalid compact tree');
  return walk(values[node.split_feature]<=Number(node.threshold)?node.left_child:node.right_child,values);
}

export function evaluateCompactNfp(artifact:CompactNfpArtifact, values:Readonly<Record<string,number|null|undefined>>) {
  const expected=[...Object.keys(contract.features),...Object.keys(contract.derived),...Object.keys(contract.features).map(f=>`${f}_age`)];
  if (artifact.schema_version!==1 || artifact.contract!==contract.version || JSON.stringify(artifact.features)!==JSON.stringify(expected)) throw new Error('Compact feature contract mismatch');
  const raw=artifact.features.map(f=>values[f]!=null && Number.isFinite(values[f])?values[f]!:null);
  const prepared=[...raw,...raw.map(v=>v==null?1:0)].map((v,i)=>v??artifact.medians[i]);
  if (prepared.length!==artifact.medians.length || !prepared.every(Number.isFinite)) throw new Error('Invalid compact preprocessing');
  let margin:number;
  if (artifact.candidate.kind==='tree') {
    if (!artifact.trees?.length) throw new Error('Compact tree artifact missing');
    margin=artifact.trees.reduce((sum,t)=>sum+walk(t.tree_structure,prepared),0);
  } else {
    const {mean,scale,coefficients,intercept}=artifact;
    if (!mean || !scale || !coefficients || intercept==null || [mean.length,scale.length,coefficients.length].some(n=>n!==prepared.length)) throw new Error('Compact linear artifact missing');
    margin=intercept+prepared.reduce((sum,v,i)=>sum+((v-mean[i])/scale[i])*coefficients[i],0);
    if (artifact.candidate.kind==='ridge') {
      if (!artifact.residual_scale || artifact.residual_scale<=0) throw new Error('Ridge probability scale missing');
      margin/=artifact.residual_scale;
    } else if (artifact.candidate.kind!=='logistic') throw new Error('Unknown compact estimator');
  }
  const probability=1/(1+Math.exp(-Math.max(-35,Math.min(35,margin))));
  return {probability,direction:probability>=artifact.threshold?'Beat' as const:'Miss' as const};
}

/** Conditional training artifacts are evaluable for parity, never verified live calls. */
export function forecastCompactNfpShadow(artifact:CompactNfpArtifact, origin:NfpOrigin, observations:readonly NfpEvidence[]) {
  const snapshot=buildNfpInputSnapshot(origin,observations);
  const result=evaluateCompactNfp(artifact,snapshot.model_values);
  const reasons:string[]=[];
  if (artifact.status!=='verified-prospective-shadow') reasons.push('conditional-training-history');
  if (!snapshot.ready) reasons.push('insufficient-verified-inputs');
  if (Date.parse(artifact.training_end)>=Date.parse(snapshot.cutoff)) reasons.push('training-outcomes-after-cutoff');
  return {snapshot,model:artifact.candidate.name,productionAllowed:false,
    probability:reasons.length?null:result.probability,direction:reasons.length?null:result.direction,reasons};
}
