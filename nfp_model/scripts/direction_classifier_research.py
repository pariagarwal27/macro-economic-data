"""Conditional walk-forward research for NFP beat/miss classification.

This is a candidate evaluation only. It does not promote a model or create a
live forecast artifact because historical consensus/source vintages are not
verified to the live point-in-time evidence contract.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import MissingIndicator, SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, brier_score_loss,
                             confusion_matrix, roc_auc_score)
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import StandardScaler

import train_nfp_ridge as base
import train_compact_nfp_ridge as compact
import train_surprise_midas_ensemble as legacy

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results/direction_classifier_final_2026-11-16"
ARTIFACT = ROOT / "results/nfp-direction-classifier.json"
FEATURES = list(dict.fromkeys([
    "current_consensus", "previous_nfp", "previous_surprise",
    "initial_claims_4week_avg", "initial_claims_4week_change",
    "continuing_claims_4week_avg", "continuing_claims_4week_change",
    "jolts_openings_change", "jolts_hires_change",
    "ism_mfg_employment_latest", "ism_services_employment_latest",
    "adp_current_change", "adp_current_surprise",
    "ces_aggregate_weekly_hours_change_latest",
]))
CONFIGS = [
    {"name": "lgbm_depth1_50", "max_depth": 1, "num_leaves": 2,
     "min_child_samples": 20, "n_estimators": 50, "learning_rate": 0.03},
    {"name": "lgbm_depth1_100", "max_depth": 1, "num_leaves": 2,
     "min_child_samples": 20, "n_estimators": 100, "learning_rate": 0.03},
    {"name": "lgbm_depth2_50", "max_depth": 2, "num_leaves": 4,
     "min_child_samples": 20, "n_estimators": 50, "learning_rate": 0.03},
    {"name": "lgbm_depth2_100", "max_depth": 2, "num_leaves": 4,
     "min_child_samples": 20, "n_estimators": 100, "learning_rate": 0.03},
    {"name": "balanced_depth1_50", "max_depth": 1, "num_leaves": 2,
     "min_child_samples": 20, "n_estimators": 50, "learning_rate": 0.03,
     "class_weight": "balanced"},
    {"name": "balanced_depth1_100", "max_depth": 1, "num_leaves": 2,
     "min_child_samples": 20, "n_estimators": 100, "learning_rate": 0.03,
     "class_weight": "balanced"},
    {"name": "balanced_depth2_50", "max_depth": 2, "num_leaves": 4,
     "min_child_samples": 20, "n_estimators": 50, "learning_rate": 0.03,
     "class_weight": "balanced"},
    {"name": "balanced_depth2_100", "max_depth": 2, "num_leaves": 4,
     "min_child_samples": 20, "n_estimators": 100, "learning_rate": 0.03,
     "class_weight": "balanced"},
]


def make_classifier(config):
    prep = FeatureUnion([
        ("values", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("missing", MissingIndicator(features="all")),
    ])
    model = legacy.lgb.LGBMClassifier(
        objective="binary", num_leaves=config["num_leaves"],
        max_depth=config["max_depth"], min_child_samples=config["min_child_samples"],
        n_estimators=config["n_estimators"], learning_rate=config["learning_rate"],
        class_weight=config.get("class_weight"),
        reg_lambda=1.0, max_bin=31, n_jobs=1, random_state=42,
        deterministic=True, force_col_wise=True, verbosity=-1,
    )
    return Pipeline([("features", prep), ("scale", StandardScaler()), ("model", model)])


def make_logistic():
    prep = FeatureUnion([
        ("values", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("missing", MissingIndicator(features="all")),
    ])
    return Pipeline([
        ("features", prep), ("scale", StandardScaler()),
        ("model", LogisticRegression(C=0.1, max_iter=2000, class_weight=None)),
    ])


def origins(data, start, end):
    return data.index[data.target_month.between(start, end)].tolist()


def training_rows(data, origin):
    eligible = compact.training_indices(data, origin, "rolling120")
    train = data.loc[eligible]
    return train.loc[train.target_actual.notna() & train.current_consensus.notna()]


def predict_month(data, origin, make_model):
    train = training_rows(data, origin)
    if len(train) < 60:
        return None
    labels = (train.target_actual.astype(float) > train.current_consensus.astype(float)).astype(int)
    if labels.nunique() < 2:
        return None
    model = make_model()
    model.fit(train[FEATURES].astype(float), labels)
    row = data.loc[[origin], FEATURES].astype(float)
    return float(model.predict_proba(row)[0, list(model.named_steps["model"].classes_).index(1)])


def metrics(rows):
    frame = pd.DataFrame(rows)
    if frame.empty:
        return {"months": 0}
    actual = frame.actual_above.to_numpy(int)
    probability = frame.probability.to_numpy(float)
    predicted = (probability >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    auc = float(roc_auc_score(actual, probability)) if len(np.unique(actual)) == 2 else None
    return {
        "months": int(len(frame)),
        "actual_above": int(actual.sum()),
        "actual_below_or_equal": int(len(actual) - actual.sum()),
        "predicted_above_at_50pct": int(predicted.sum()),
        "accuracy_pct": float(100 * accuracy_score(actual, predicted)),
        "balanced_accuracy_pct": float(100 * balanced_accuracy_score(actual, predicted)),
        "brier_score": float(brier_score_loss(actual, probability)),
        "auc": auc,
        "confusion": {"true_below": int(tn), "false_above": int(fp),
                      "missed_beats": int(fn), "true_above": int(tp)},
        "always_above_accuracy_pct": float(100 * np.mean(actual == 1)),
        "always_above_balanced_accuracy_pct": float(100 * balanced_accuracy_score(actual, np.ones_like(actual))),
        "always_above_brier_score": float(brier_score_loss(actual, np.ones_like(actual, dtype=float))),
    }


def walk_tree(node, values):
    if "leaf_value" in node:
        return float(node["leaf_value"])
    feature = int(node["split_feature"])
    threshold = float(node["threshold"])
    left = values[feature] <= threshold if "<=" in node.get("decision_type", "<=") else values[feature] > threshold
    return walk_tree(node["left_child"] if left else node["right_child"], values)


def export_final_classifier(data, config):
    eligible = data.loc[data.target_actual.notna() & data.current_consensus.notna()].copy()
    training = eligible.tail(120)
    labels = (training.target_actual.astype(float) > training.current_consensus.astype(float)).astype(int)
    if labels.nunique() < 2:
        raise ValueError("Final classifier training window must contain both direction classes")
    model = make_classifier(config)
    model.fit(training[FEATURES].astype(float), labels)
    preprocess = model.named_steps["features"]
    transforms = dict(preprocess.transformer_list)
    value_imputer = transforms["values"]
    missing_imputer = transforms["missing"]
    scaler = model.named_steps["scale"]
    booster = model.named_steps["model"].booster_
    probe_row = training.iloc[[-1]][FEATURES].astype(float)
    raw_values = [float(probe_row.iloc[0][feature]) if pd.notna(probe_row.iloc[0][feature]) else None
                  for feature in FEATURES]
    prepared_values = [float(value) if pd.notna(value) else float(value_imputer.statistics_[i])
                       for i, value in enumerate(raw_values)]
    missing_values = [1.0 if value is None else 0.0 for value in raw_values]
    scaled = scaler.transform([prepared_values + missing_values])[0].tolist()
    dump = booster.dump_model()
    tree_sum = sum(walk_tree(tree["tree_structure"], scaled) for tree in dump["tree_info"])
    raw_margin = float(booster.predict([scaled], raw_score=True)[0])
    output = {
        "model": "nfp_beat_miss_lgbm",
        "artifact_version": "2026-11-16-direction-lgbm-depth1-50-v1",
        "artifact_schema_version": 1,
        "model_status": "experimental; conditional diagnostic did not beat always-above baseline",
        "target": "first-release NFP > same-month consensus",
        "training_window": "rolling120",
        "training_rows": int(len(training)),
        "first_training_month": str(training.target_month.min()),
        "last_training_month": str(training.target_month.max()),
        "selected_validation_config": config,
        "direction_threshold": 0.5,
        "selected_features": FEATURES,
        "medians": [float(value) if np.isfinite(value) else None for value in value_imputer.statistics_],
        "scale_mean": scaler.mean_.astype(float).tolist(),
        "scale_scale": scaler.scale_.astype(float).tolist(),
        "initial_score": raw_margin - tree_sum,
        "trees": dump["tree_info"],
        "probe": {
            "values": {feature: value for feature, value in zip(FEATURES, raw_values) if value is not None},
            "raw_margin": raw_margin,
            "probability_above": float(model.predict_proba(probe_row)[0, 1]),
        },
    }
    ARTIFACT.write_text(json.dumps(output, separators=(",", ":")), encoding="utf-8")
    return {"artifact": str(ARTIFACT), "training_rows": len(training),
            "first_training_month": output["first_training_month"],
            "last_training_month": output["last_training_month"]}


def main():
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite {OUTPUT}; choose a fresh dated output directory.")
    with sqlite3.connect(base.ROOT / "data/databases/nfp_new.sqlite3") as connection:
        raw = pd.read_sql_query("SELECT * FROM nfp_training ORDER BY target_month", connection)
        data, *_ = compact.build_inputs(connection, raw)

    val_ids = origins(data, "2021-01", "2023-12")
    test_ids = origins(data, "2024-01", "2026-12")
    validation_predictions = {}
    for config in CONFIGS:
        name = config["name"]
        validation_predictions[name] = []
        for origin in val_ids:
            probability = predict_month(data, origin, lambda c=config: make_classifier(c))
            if probability is not None:
                row = data.loc[origin]
                validation_predictions[name].append({
                    "target_month": row.target_month,
                    "actual_above": int(float(row.target_actual) > float(row.current_consensus)),
                    "probability": probability,
                })

    # The objective is direction, so select by validation balanced accuracy;
    # Brier score remains reported as a secondary probability diagnostic.
    selected = min(CONFIGS, key=lambda c: (
        -metrics(validation_predictions[c["name"]]).get("balanced_accuracy_pct", 0),
        metrics(validation_predictions[c["name"]]).get("brier_score", float("inf")),
        c["max_depth"], c["n_estimators"],
    ))
    test_candidates = {c["name"]: [] for c in CONFIGS}
    test_predictions = {"regularized_logistic": []}
    for origin in test_ids:
        row = data.loc[origin]
        label = int(float(row.target_actual) > float(row.current_consensus))
        for config in CONFIGS:
            probability = predict_month(data, origin, lambda c=config: make_classifier(c))
            if probability is not None:
                test_candidates[config["name"]].append({
                    "target_month": row.target_month,
                    "actual_above": label,
                    "probability": probability,
                })
        probability = predict_month(data, origin, make_logistic)
        if probability is not None:
            test_predictions["regularized_logistic"].append({
                "target_month": row.target_month,
                "actual_above": label,
                "probability": probability,
            })
    test_predictions["validation_selected_lgbm"] = test_candidates[selected["name"]]

    all_predictions = []
    for model_name, rows in test_predictions.items():
        all_predictions.extend({
            "model": model_name,
            **row,
            "direction_call": "above" if row["probability"] >= 0.5 else "below_or_equal",
        } for row in rows)
    OUTPUT.mkdir(parents=True)
    pd.DataFrame(all_predictions).to_csv(OUTPUT / "test_probabilities.csv", index=False)
    result = {
        "target": "first-release NFP > same-month consensus",
        "label_rule": "1 when first-release actual is strictly greater than stored consensus; 0 otherwise",
        "features": FEATURES,
        "selected_lgbm_config_by_validation_balanced_accuracy": selected,
        "validation_2021_2023": {name: metrics(rows) for name, rows in validation_predictions.items()},
        "diagnostic_2024_onward": {name: metrics(rows) for name, rows in test_predictions.items()},
        "status": "conditional retrospective research; not promoted",
        "final_classifier_artifact": export_final_classifier(data, selected),
        "limitations": [
            "Historical consensus and source vintages are not independently verified at the project cutoff.",
            "2024 onward has been inspected in prior work; this diagnostic is not an untouched holdout.",
            "The comparison is research only and does not establish prospective directional skill.",
            "A research classifier artifact is exported for review; it is not wired into the dashboard or promoted.",
        ],
    }
    (OUTPUT / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
