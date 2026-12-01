import runtime from "../../nfp_model/results/unified_main_nfp/runtime.json";
import selected from "../../nfp_model/results/unified_main_nfp/selection.json";
import registry from "../../nfp_model/results/active_nfp_direction_model.json";
import { forecastNfpForRelease, predictNfpDirection, NFP_MODEL_ID, NFP_MODEL_HASH, NFP_MODEL_THRESHOLD, type NfpModelRelease, type NfpCalendarEvent } from "./nfp-live-model";
export { NFP_MODEL_ID, NFP_MODEL_HASH };
export type NfpDirectionCall = "beat" | "miss";
export type NfpDirectionSnapshot = {
  targetMonth: string; releaseAt: string; asOf: string;
  status: "awaiting-consensus" | "experimental" | "insufficient-inputs";
  model: string; modelStatus: string; consensus: number | null;
  probabilityAbove: number | null; directionCall: NfpDirectionCall | null;
  threshold: number; featureCount: number; featureTotal: number;
  inputs: Record<string, number | null>; sourceReleaseCount: number;
};
export function nfpDirectionReadiness() {
  const compatible = registry.active_model === NFP_MODEL_ID && registry.artifact_sha256 === NFP_MODEL_HASH
    && selected.modelId === NFP_MODEL_ID && selected.threshold === NFP_MODEL_THRESHOLD;
  return { shadowAllowed: compatible && registry.shadow_allowed,
    productionAllowed: compatible && registry.production_allowed,
    artifactCompatible: compatible, candidatePromoted: registry.candidate_promoted,
    evidenceContract: registry.dashboard_evidence_contract,
    verifiedInputsReady: registry.dashboard_evidence_contract === "verified-pre-release-v1",
    model: NFP_MODEL_ID,
    modelStatus: runtime.model_status, performanceScope: registry.performance_scope,
    reason: compatible ? "Input repair in progress: verified capture times, source vintages and explicit target-month mapping are required. The compact rebuild has not qualified to replace the frozen model." : "Frozen model identity mismatch.",
    featureTotal: runtime.selected_features.length };
}
export function predictNfpBeatProbability(values: Readonly<Record<string, number | null | undefined>>) {
  const result = predictNfpDirection(values);
  return { probabilityAbove: result.probabilityBeat, featureCount: result.featureCount, featureTotal: result.featureTotal };
}
export function nfpDirectionProbe() { return predictNfpBeatProbability(runtime.probes[0].values).probabilityAbove; }
export function forecastNfpDirectionForRelease(input: { targetMonth: string; releaseAt: string; asOf: string; releases: readonly NfpModelRelease[]; calendarEvents: readonly NfpCalendarEvent[] }): NfpDirectionSnapshot {
  if (!nfpDirectionReadiness().artifactCompatible) throw new Error("Frozen NFP artifact mismatch");
  const result = forecastNfpForRelease(input);
  const evidenceReady = nfpDirectionReadiness().verifiedInputsReady;
  return { targetMonth: result.targetMonth, releaseAt: result.releaseAt, asOf: result.asOf,
    status: result.status === "awaiting-consensus" ? "awaiting-consensus" : !evidenceReady || result.status === "awaiting-inputs" ? "insufficient-inputs" : result.status,
    model: result.model, modelStatus: result.modelStatus, consensus: result.consensus,
    probabilityAbove: evidenceReady ? result.probabilityBeat : null, directionCall: !evidenceReady ? null : result.direction === "Beat" ? "beat" : result.direction === "Miss" ? "miss" : null,
    threshold: NFP_MODEL_THRESHOLD, featureCount: result.featureCount, featureTotal: result.featureTotal,
    inputs: result.inputs, sourceReleaseCount: result.sourceReleaseCount };
}
