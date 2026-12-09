import {numericRuntime as artifact} from './nfp-frozen-artifacts';

type Node={split_feature?:number;threshold?:number|string;default_left?:boolean;decision_type?:string;missing_type?:string;
 left_child?:Node;right_child?:Node;leaf_value?:number};
export const NFP_NUMERIC_HASH=artifact.modelSha256;
export type NfpNumericEstimate={model:string;modelHash:string;estimateK:number;lower80K:number;upper80K:number;
 numericDirection:'beat'|'miss';maeK:number;consensusMaeK:number;backtestMonths:number};
function walk(node:Node,values:(number|null)[]):number {
 if(node.leaf_value!=null)return node.leaf_value;
 if(node.split_feature==null||!node.left_child||!node.right_child||node.decision_type!=='<=')throw new Error('Invalid numeric NFP tree');
 let value=values[node.split_feature];
 if(value==null){
  if(node.missing_type==='NaN')return walk(node.default_left?node.left_child:node.right_child,values);
  value=0;
 }
 if(node.missing_type==='Zero'&&Math.abs(value)<=1e-35)return walk(node.default_left?node.left_child:node.right_child,values);
 return walk(value<=Number(node.threshold)?node.left_child:node.right_child,values);
}
export function predictNfpNumber(inputs:Readonly<Record<string,number|null|undefined>>,consensus:number):NfpNumericEstimate {
 if(!Number.isFinite(consensus))throw new Error('Numeric forecast requires consensus');
 const values=artifact.features.map(f=>Number.isFinite(inputs[f])?Number(inputs[f]):null);
 const surprise=artifact.trees.reduce((sum,tree)=>sum+walk(tree.tree_structure as Node,values),0);
 const estimateK=consensus+surprise;
 return {model:artifact.model,modelHash:NFP_NUMERIC_HASH,estimateK,lower80K:estimateK-artifact.radius80K,
  upper80K:estimateK+artifact.radius80K,numericDirection:estimateK>consensus?'beat':'miss',
  maeK:artifact.backtest.numeric.mae_k,consensusMaeK:artifact.backtest.consensus.mae_k,backtestMonths:artifact.backtest.numeric.n};
}
