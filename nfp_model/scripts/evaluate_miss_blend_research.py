"""Evaluate a past-only blend of the frozen Beat score and balanced-logistic score.

Research only. Historical source vintages and release-time inputs are conditional.
Run from the repository root:
  python nfp_model/scripts/evaluate_miss_blend_research.py
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "results/compact_rebuild_2026-11-18-v4/matched_frozen.csv"
DEFAULT_OUTPUT = ROOT / "results/miss_optimization_2026-11-18/adaptive_blend"
WEIGHTS = tuple(np.round(np.arange(0.0, 1.001, 0.1), 2))
THRESHOLDS = tuple(np.round(np.arange(0.35, 0.651, 0.025), 3))
WINDOW = 24
MIN_PRIOR = 12


def metrics(rows, calls):
    actual = rows["actual_above"].to_numpy(dtype=int)
    calls = np.asarray(calls, dtype=int)
    correct_miss = int(np.sum((actual == 0) & (calls == 0)))
    false_beat = int(np.sum((actual == 0) & (calls == 1)))
    false_miss = int(np.sum((actual == 1) & (calls == 0)))
    correct_beat = int(np.sum((actual == 1) & (calls == 1)))
    return {
        "months": int(len(rows)),
        "correct": int(np.sum(actual == calls)),
        "accuracy_pct": round(100 * float(np.mean(actual == calls)), 2),
        "balanced_accuracy_pct": round(100 * float(balanced_accuracy_score(actual, calls)), 2),
        "misses_caught": correct_miss,
        "misses_total": correct_miss + false_beat,
        "miss_recall_pct": round(100 * correct_miss / (correct_miss + false_beat), 2)
            if correct_miss + false_beat else None,
        "beats_caught": correct_beat,
        "beats_total": correct_beat + false_miss,
        "beat_recall_pct": round(100 * correct_beat / (correct_beat + false_miss), 2)
            if correct_beat + false_miss else None,
        "confusion": {
            "correct_miss": correct_miss,
            "false_beat": false_beat,
            "false_miss": false_miss,
            "correct_beat": correct_beat,
        },
    }


def select_blend(prior):
    actual = prior["actual_above"].to_numpy(dtype=int)
    old = prior["score"].to_numpy(dtype=float)
    balanced = prior["logistic_balanced"].to_numpy(dtype=float)
    majority_accuracy = max(float(np.mean(actual)), 1.0 - float(np.mean(actual)))
    candidates = []
    for weight in WEIGHTS:
        probability = weight * old + (1.0 - weight) * balanced
        for threshold in THRESHOLDS:
            calls = (probability >= threshold).astype(int)
            accuracy = float(np.mean(calls == actual))
            if accuracy + 1e-12 < majority_accuracy:
                continue
            miss_recall = float(np.sum((calls == 0) & (actual == 0)) / max(np.sum(actual == 0), 1))
            balanced_accuracy = float(balanced_accuracy_score(actual, calls))
            # Prefer miss balance when balanced accuracy ties, then total accuracy.
            rank = (balanced_accuracy, miss_recall, accuracy, -abs(threshold - 0.5), weight, threshold)
            candidates.append((rank, weight, threshold, accuracy, balanced_accuracy, miss_recall, majority_accuracy))
    if not candidates:
        return 1.0, 0.5, None
    _, weight, threshold, accuracy, balanced_accuracy, miss_recall, majority_accuracy = max(candidates)
    return weight, threshold, {
        "prior_months": int(len(prior)),
        "prior_majority_accuracy_pct": round(100 * majority_accuracy, 2),
        "selected_validation_accuracy_pct": round(100 * accuracy, 2),
        "selected_validation_balanced_accuracy_pct": round(100 * balanced_accuracy, 2),
        "selected_validation_miss_recall_pct": round(100 * miss_recall, 2),
    }


def run(source, output):
    data = pd.read_csv(source).sort_values("target_month").reset_index(drop=True)
    required = {"target_month", "actual_above", "score", "forecast", "logistic_balanced"}
    missing = sorted(required - set(data.columns))
    if missing:
        raise ValueError(f"Missing columns in matched history: {missing}")
    if data["target_month"].duplicated().any():
        raise ValueError("Duplicate target months in matched history")
    if data[["actual_above", "score", "logistic_balanced"]].isna().any().any():
        raise ValueError("Matched history has missing labels or candidate scores")

    rows = []
    for idx, origin in data.iterrows():
        if idx < MIN_PRIOR:
            weight, threshold, validation = 1.0, 0.5, None
            selection = "frozen_fallback_insufficient_history"
        else:
            prior = data.iloc[max(0, idx - WINDOW):idx]
            weight, threshold, validation = select_blend(prior)
            selection = "past_only_blend_search" if validation else "frozen_fallback_no_qualified_blend"
        probability = weight * float(origin.score) + (1.0 - weight) * float(origin.logistic_balanced)
        call = int(probability >= threshold)
        rows.append({
            "target_month": origin.target_month,
            "release_date": origin.release_date,
            "actual": origin.actual,
            "consensus": origin.consensus,
            "actual_above": int(origin.actual_above),
            "frozen_score": float(origin.score),
            "frozen_call": int(float(origin.score) >= 0.5),
            "frozen_forecast_label": origin.forecast,
            "balanced_logistic_probability_above": float(origin.logistic_balanced),
            "prior_window_months": min(idx, WINDOW),
            "blend_weight_frozen": weight,
            "blend_weight_logistic": round(1.0 - weight, 2),
            "threshold": threshold,
            "blended_probability_above": probability,
            "blend_call": call,
            "blend_forecast": "Beat" if call else "Miss",
            "blend_correct": call == int(origin.actual_above),
            "frozen_correct": (origin.forecast == "Beat") == (int(origin.actual_above) == 1),
            "selection": selection,
            "selection_validation": json.dumps(validation, sort_keys=True) if validation else None,
        })

    result = pd.DataFrame(rows)
    result["always_beat_call"] = 1
    actual = data["actual_above"].to_numpy(dtype=int)
    summary = {
        "status": "research_only_not_promoted",
        "source": str(Path(source).resolve()),
        "period": {"first_month": str(data.target_month.iloc[0]), "last_month": str(data.target_month.iloc[-1])},
        "selection": {
            "rule": "Each origin uses only the prior 24 matched forecasts; after 12 prior rows, search 0.10 blend weights and 0.025 probability thresholds. Keep settings at least as accurate as prior-window majority, then maximize balanced accuracy, miss recall, and total accuracy in that order.",
            "window_months": WINDOW,
            "minimum_prior_months": MIN_PRIOR,
            "fallback": "frozen score at 0.50",
            "candidate_features": ["frozen dashboard score", "chronological balanced-logistic probability"],
            "weight_grid": list(WEIGHTS),
            "threshold_grid": list(THRESHOLDS),
        },
        "metrics": {},
        "limitations": [
            "Matched history has only 58 releases and is not an untouched prospective sample.",
            "Consensus and predictor source vintages are not certified at the historical forecast cutoffs.",
            "Selection grid and window are exploratory; prospective shadow forecasts are required before promotion.",
        ],
    }
    for label, mask in {
        "matched58": np.ones(len(data), dtype=bool),
        "2024_onward": data.target_month.ge("2024-01").to_numpy(),
    }.items():
        subset = result.loc[mask]
        y = data.loc[mask, "actual_above"].to_numpy(dtype=int)
        summary["metrics"][label] = {
            "adaptive_blend": metrics(data.loc[mask], subset.blend_call),
            "frozen_model": metrics(data.loc[mask], subset.frozen_call),
            "always_beat": metrics(data.loc[mask], np.ones(len(subset), dtype=int)),
        }
    summary["selection_counts"] = result.selection.value_counts().to_dict()

    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / "adaptive_blend_predictions.csv", index=False)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(json.dumps(run(args.input, args.output), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
