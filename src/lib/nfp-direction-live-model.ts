import {baseRuntime as runtime,frozenAdp as adpOverride,frozenCorrections as corrections} from './nfp-frozen-artifacts';
import selected from "../../nfp_model/results/unified_main_nfp/selection.json";
import registry from "../../nfp_model/results/active_nfp_direction_model.json";
import { nfpArtifactHash } from "./nfp-artifact-hash";
import { nfpCutoff } from "./nfp-input-contract";
import { applyFullNfpCorrections } from "./nfp-full-corrections";
import { forecastNfpForRelease, predictNfpDirection, NFP_MODEL_ID as BASE_MODEL_ID, NFP_MODEL_HASH as BASE_MODEL_HASH, NFP_MODEL_THRESHOLD, type NfpModelRelease, type NfpCalendarEvent, type NfpAdpIndustryCapture } from "./nfp-live-model";
export const NFP_MODEL_ID = registry.selected_candidate;
export const NFP_MODEL_HASH = registry.selected_candidate_artifact_sha256;
export type NfpDirectionCall = "beat" | "miss";
export type NfpDirectionSnapshot = {
  targetMonth: string; releaseAt: string; asOf: string;
  status: "awaiting-consensus" | "experimental" | "insufficient-inputs";
  model: string; modelStatus: string; consensus: number | null;
  probabilityAbove: number | null; directionCall: NfpDirectionCall | null;
  threshold: number; featureCount: number; featureTotal: number;
  inputs: Record<string, number | null>; sourceReleaseCount: number;
  adpMissProbability?: number | null; correctionApplied?: boolean;
  adpIndustry?: NfpAdpIndustryCapture | null;
  correctionTrace?: ReturnType<typeof applyFullNfpCorrections> | null;
};

const ADP_SECTORS = ["natural_resources_mining","construction","manufacturing","trade_transportation_utilities",
  "information","financial_activities","professional_business_services","education_health_services",
  "leisure_hospitality","other_services"];
const ADP_CYCLICAL_SECTORS = ["construction","manufacturing","trade_transportation_utilities","professional_business_services"];

function easternDate(value: string) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit",
  }).formatToParts(new Date(value)).map(part => [part.type,part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function adpMissRisk(capture: NfpAdpIndustryCapture | null | undefined, targetMonth: string,
  releaseAt: string, asOf: string, consensus: number | null, updated=false) {
  if (!capture || consensus == null || capture.period !== targetMonth
    || !Number.isFinite(Date.parse(capture.capturedAt))
    || Date.parse(capture.capturedAt) > Date.parse(updated?asOf:nfpCutoff(releaseAt,asOf))
    || !/^\d{4}-\d{2}-\d{2}$/.test(capture.releaseDate)
    || (updated?capture.releaseDate>easternDate(asOf):capture.releaseDate >= easternDate(nfpCutoff(releaseAt)))
    || ADP_SECTORS.some(sector => !Number.isFinite(capture.values[sector]))) return null;
  const values = capture.values;
  const row = [
    ADP_SECTORS.filter(sector => values[sector] > 0).length / ADP_SECTORS.length,
    ADP_CYCLICAL_SECTORS.reduce((sum, sector) => sum + values[sector],0) / 1000,
    ADP_SECTORS.reduce((sum, sector) => sum + values[sector],0) / 1000 - consensus,
  ];
  const scaled = row.map((value,index) => (value - adpOverride.scaler_center[index]) / adpOverride.scaler_scale[index]);
  const logit = Number(adpOverride.intercept) + scaled.reduce((sum,value,index) => sum + value * adpOverride.coefficients[index],0);
  return {probability:1 / (1 + Math.exp(-logit)),features:row};
}
export function nfpDirectionReadiness() {
  const candidateHash = nfpArtifactHash({baseHash:BASE_MODEL_HASH,corrections,adp:adpOverride});
  const correctionShapeValid = adpOverride.model_id === "nfp_adp_breadth_override_v1"
    && adpOverride.features.join(",") === "breadth,cyclical_k,private_minus_consensus_k"
    && adpOverride.coefficients.length === adpOverride.features.length
    && adpOverride.scaler_center.length === adpOverride.features.length
    && adpOverride.scaler_scale.length === adpOverride.features.length
    && adpOverride.scaler_scale.every(value => Number.isFinite(value) && value !== 0)
    && Number.isFinite(adpOverride.intercept)
    && Number.isFinite(adpOverride.miss_probability_threshold);
  const compatible = registry.active_model === BASE_MODEL_ID && registry.artifact_sha256 === BASE_MODEL_HASH
    && selected.modelId === BASE_MODEL_ID && selected.threshold === NFP_MODEL_THRESHOLD
    && registry.selected_candidate_artifact_sha256 === candidateHash && correctionShapeValid;
  return { shadowAllowed: compatible && registry.shadow_allowed,
    productionAllowed: compatible && registry.production_allowed,
    artifactCompatible: compatible, candidatePromoted: registry.candidate_promoted,
    evidenceContract: registry.dashboard_evidence_contract,
    verifiedInputsReady: registry.dashboard_evidence_contract === "verified-pre-release-v1",
    model: NFP_MODEL_ID,
    modelHash: NFP_MODEL_HASH,
    modelStatus: "Final full NFP hybrid. Shared correction scorer reproduces 43/58 historical calls (74.1%) using original chronological LightGBM scores. Future accuracy is unverified.",
    performanceScope: registry.selected_candidate_performance,
    reason: compatible ? "The ADP report is captured before the forecast cutoff and source-hashed. Other predictor vintages and consensus are not fully verified, so this remains a shadow forecast and production is disabled." : "Frozen model or ADP correction artifact identity mismatch.",
    featureTotal: runtime.selected_features.length };
}
export function predictNfpBeatProbability(values: Readonly<Record<string, number | null | undefined>>) {
  const result = predictNfpDirection(values);
  return { probabilityAbove: result.probabilityBeat, featureCount: result.featureCount, featureTotal: result.featureTotal };
}
export function nfpDirectionProbe() { return predictNfpBeatProbability(runtime.probes[0].values).probabilityAbove; }
export function forecastNfpDirectionForRelease(input: { targetMonth: string; releaseAt: string; asOf: string; releases: readonly NfpModelRelease[]; calendarEvents: readonly NfpCalendarEvent[]; adpIndustry?: NfpAdpIndustryCapture | null; inputMode?:'frozen'|'updated-pre-release' }): NfpDirectionSnapshot {
  if (!nfpDirectionReadiness().artifactCompatible) throw new Error("Frozen NFP artifact mismatch");
  const result = forecastNfpForRelease(input);
  const base = predictNfpDirection(result.inputs);
  const adp = adpMissRisk(input.adpIndustry,input.targetMonth,input.releaseAt,input.asOf,result.consensus,input.inputMode==='updated-pre-release');
  const features = {...result.inputs,
    consensus_vs_trend:result.consensus!=null&&result.inputs.average_previous_3_months!=null
      ?result.consensus-result.inputs.average_previous_3_months:null,
    adp_vs_consensus:result.consensus!=null&&result.inputs.adp_current_change!=null
      ?result.inputs.adp_current_change-result.consensus:null};
  const trace=applyFullNfpCorrections({targetMonth:input.targetMonth,releaseAt:input.releaseAt,asOf:input.asOf,
    baseScore:base.probabilityBeat,features,adp:adp?.features??null,
    recentBeatRate:result.inputs.prior_outcome_beat_rate_12});
  const adpMissProbability = trace.adpMissProbability;
  const correctionApplied = trace.correctionApplied;
  const direction = trace.direction;
  const coverageReady = base.featureCount >= Math.ceil(base.featureTotal * .70);
  const ready = result.consensus != null && coverageReady && adpMissProbability != null
    && result.inputs.prior_outcome_beat_rate_12!=null;
  return { targetMonth: result.targetMonth, releaseAt: result.releaseAt, asOf: result.asOf,
    status: result.consensus == null ? "awaiting-consensus" : ready ? "experimental" : "insufficient-inputs",
    model: NFP_MODEL_ID, modelStatus: nfpDirectionReadiness().modelStatus, consensus: result.consensus,
    // Rule overrides do not form a calibrated final probability. Keep individual scores in the trace.
    probabilityAbove: null,
    directionCall: !ready ? null : direction === "Beat" ? "beat" : "miss",
    threshold: NFP_MODEL_THRESHOLD, featureCount: result.featureCount, featureTotal: result.featureTotal,
    inputs: {...features,adp_industry_breadth:adp?.features[0]??null,
      adp_industry_cyclical_k:adp?.features[1]??null,
      adp_industry_minus_nfp_consensus_k:adp?.features[2]??null},
    sourceReleaseCount: result.sourceReleaseCount, adpMissProbability, correctionApplied,
    adpIndustry: adpMissProbability == null ? null : input.adpIndustry,correctionTrace:trace };
}
