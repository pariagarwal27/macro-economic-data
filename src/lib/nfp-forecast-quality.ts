import type {NfpNumericEstimate} from './nfp-numeric-model';
export const NFP_PUBLICATION_POLICY_VERSION='labor-warnings-and-numeric-validation-v1';

/** Qualifies publication without changing the frozen classifier or its recorded call. */
export function assessNfpForecastQuality(inputs:Readonly<Record<string,number|null|undefined>>,
 baseScore:number|null|undefined,numeric:NfpNumericEstimate|null){
 const warnings:string[]=[];
 const valid=(name:string)=>typeof inputs[name]==='number'&&Number.isFinite(inputs[name]);
 if(valid('ism_services_employment_latest')&&inputs.ism_services_employment_latest!<50)warnings.push('Services employment is contracting');
 if(valid('adp_current_surprise')&&inputs.adp_current_surprise!<0)warnings.push('ADP missed its own consensus');
 if(valid('jolts_hires_change')&&inputs.jolts_hires_change!<0)warnings.push('JOLTS hiring is declining');
 if(valid('continuing_claims_4week_change')&&inputs.continuing_claims_4week_change!>0)warnings.push('Continuing claims are rising');
 const weakBase=typeof baseScore==='number'&&Number.isFinite(baseScore)&&Math.abs(baseScore-.5)<.1;
 return {policyVersion:NFP_PUBLICATION_POLICY_VERSION,signalWarnings:warnings,
  directionCaution:weakBase&&warnings.length>=2,
  numericPublishable:!!numeric&&Number.isFinite(numeric.maeK)&&Number.isFinite(numeric.consensusMaeK)&&numeric.backtestMonths>=24&&numeric.maeK<numeric.consensusMaeK,
  numericReason:!numeric?'No numeric model result':numeric.maeK>=numeric.consensusMaeK?'Numeric model has not beaten the consensus error benchmark':'Historical error is lower than consensus; prospective accuracy remains unverified'};
}
