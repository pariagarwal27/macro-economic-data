"""Retrain the NFP beat/at-or-below classifier using chronological selection.

This creates a new conditional research artifact and report. It does not
promote a model or certify historical point-in-time input vintages.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score, brier_score_loss, confusion_matrix

import direction_classifier_research as research
import train_nfp_ridge as base
import train_compact_nfp_ridge as compact

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results/direction_classifier_retrained_2026-11-17"
ARTIFACT = ROOT / "results/nfp-direction-classifier-2026-11-17.json"
THRESHOLDS = [0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65]


def score(rows, threshold):
    frame = pd.DataFrame(rows)
    if frame.empty:
        return {"months": 0}
    actual = frame.actual_above.to_numpy(dtype=int)
    probability = frame.probability.to_numpy(dtype=float)
    predicted = (probability >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    accuracy = float(np.mean(predicted == actual))
    return {
        "months": int(len(frame)),
        "actual_beat": int(actual.sum()),
        "actual_at_or_below": int(len(actual) - actual.sum()),
        "predicted_beat": int(predicted.sum()),
        "accuracy_pct": 100 * accuracy,
        "balanced_accuracy_pct": 100 * float(balanced_accuracy_score(actual, predicted)),
        "brier_score": float(brier_score_loss(actual, probability)),
        "threshold": float(threshold),
        "confusion": {"correct_at_or_below": int(tn), "false_beat": int(fp),
                      "missed_beats": int(fn), "correct_beats": int(tp)},
        "majority_baseline_accuracy_pct": 100 * float(max(np.mean(actual), 1 - np.mean(actual))),
    }


def predictions(data, origin_ids, config):
    result = []
    for origin in origin_ids:
        probability = research.predict_month(data, origin, lambda c=config: research.make_classifier(c))
        if probability is None:
            continue
        row = data.loc[origin]
        result.append({
            "target_month": str(row.target_month),
            "actual_above": int(float(row.target_actual) > float(row.current_consensus)),
            "probability": probability,
        })
    return result


def main():
    if OUTPUT.exists() or ARTIFACT.exists():
        raise FileExistsError("Refusing to overwrite a prior retraining result or model artifact.")

    database = ROOT / "data/databases/nfp_new.sqlite3"
    database_sha256 = base.hash_file(database)
    with sqlite3.connect(database) as connection:
        raw = pd.read_sql_query("SELECT * FROM nfp_training ORDER BY target_month", connection)
        data, *_ = compact.build_inputs(connection, raw)
    if base.hash_file(database) != database_sha256:
        raise RuntimeError("Training database changed during reconstruction")

    validation_ids = research.origins(data, "2021-01", "2023-12")
    diagnostic_ids = research.origins(data, "2024-01", "2026-12")
    validation_by_config = {
        config["name"]: predictions(data, validation_ids, config)
        for config in research.CONFIGS
    }

    candidates = []
    for config in research.CONFIGS:
        rows = validation_by_config[config["name"]]
        for threshold in THRESHOLDS:
            candidates.append({
                "configuration": config,
                "validation": score(rows, threshold),
            })
    selected = min(candidates, key=lambda candidate: (
        -candidate["validation"].get("balanced_accuracy_pct", 0),
        candidate["validation"].get("brier_score", float("inf")),
        abs(candidate["validation"].get("threshold", 0.5) - 0.5),
        candidate["configuration"]["max_depth"],
        candidate["configuration"]["n_estimators"],
    ))
    config = selected["configuration"]
    threshold = selected["validation"]["threshold"]
    diagnostic_rows = predictions(data, diagnostic_ids, config)
    diagnostic = score(diagnostic_rows, threshold)
    validation = score(validation_by_config[config["name"]], threshold)

    research.ARTIFACT = ARTIFACT
    artifact_info = research.export_final_classifier(data, config)
    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    artifact["artifact_version"] = "2026-11-17-direction-lgbm-v1"
    artifact["direction_threshold"] = threshold
    artifact["model_status"] = "experimental; conditional walk-forward evaluation; not promoted"
    ARTIFACT.write_text(json.dumps(artifact, separators=(",", ":")), encoding="utf-8")

    OUTPUT.mkdir(parents=True)
    pd.DataFrame([
        {**row, "direction_call": "beat" if row["probability"] >= threshold else "at_or_below"}
        for row in diagnostic_rows
    ]).to_csv(OUTPUT / "diagnostic_probabilities.csv", index=False)
    report = {
        "target": "first-release NFP strictly above same-month consensus",
        "label_rule": "beat when first-release actual > consensus; at-or-below otherwise",
        "selection": "Rolling 120-row fits. Choose LightGBM configuration and fixed probability threshold using only 2021-2023 validation balanced accuracy; Brier score and model simplicity break ties.",
        "threshold_candidates": THRESHOLDS,
        "selected_configuration": config,
        "selected_threshold": threshold,
        "validation_2021_2023": validation,
        "diagnostic_2024_onward": diagnostic,
        "candidate_count": len(candidates),
        "final_artifact": {**artifact_info, "artifact": str(ARTIFACT), "artifact_version": artifact["artifact_version"]},
        "database_sha256": database_sha256,
        "status": "conditional research artifact; not promoted",
        "limitations": [
            "The 2024-onward diagnostic period has already been inspected and is not an untouched holdout.",
            "Historical consensus snapshots and all source vintages are not independently verified at each forecast cutoff.",
            "The limited sample cannot support a promise that every release will be classified correctly.",
            "This retraining does not satisfy the dashboard's verified point-in-time evidence contract.",
        ],
    }
    (OUTPUT / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
