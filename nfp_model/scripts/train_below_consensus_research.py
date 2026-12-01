"""Research-only walk-forward classifier focused on below-consensus NFP.

The BLS report-review notes are retrospective context only. They are deliberately
not used as model inputs because they are published with/after the target result.
This script does not promote or wire a model into the dashboard.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.impute import MissingIndicator, SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score,
                             balanced_accuracy_score, brier_score_loss,
                             confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import StandardScaler

import train_compact_nfp_ridge as compact
import train_nfp_ridge as base

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results/below_consensus_research_2026-11-16"
DB = ROOT / "data/databases/nfp_new.sqlite3"

BASE_FEATURES = [
    "current_consensus", "previous_nfp", "previous_surprise",
    "initial_claims_4week_avg", "initial_claims_4week_change",
    "continuing_claims_4week_avg", "continuing_claims_4week_change",
    "jolts_openings_change", "jolts_hires_change",
    "ism_mfg_employment_latest", "ism_services_employment_latest",
    "adp_current_change", "adp_current_surprise",
    "ces_aggregate_weekly_hours_change_latest",
]
EXPANDED_FEATURES = BASE_FEATURES + [
    "average_previous_3_months", "previous_consensus",
    "previous_adp_bls_gap", "adp_average_last_3_months",
    "initial_claims_month_avg_change", "continuing_claims_month_avg_change",
    "ism_mfg_employment_3m_avg", "ism_services_employment_3m_avg",
    "ces_aggregate_weekly_hours_change_3m_avg",
    "consensus_gap_vs_last_nfp", "consensus_gap_vs_3m_avg",
    "last_nfp_gap_vs_3m_avg", "consensus_change_from_last_month",
]

# One concise, manually reviewed summary for each strict below-consensus month.
# Text describes BLS's reported sector mix and explicitly stated context; it does
# not claim that BLS proved the cause of the consensus miss.
REVIEW_NOTES = {
    "2016-10": ("Routine sector mix: health care, professional/business services and financial activities grew; most other major industries changed little.", "ordinary_mix"),
    "2016-11": ("Professional/business services and health care led gains; construction also rose. The release did not identify a special shock.", "ordinary_mix"),
    "2016-12": ("Health care, social assistance and food services rose; full-year job growth was slower than in 2015.", "slower_trend"),
    "2017-03": ("Professional/business services and mining grew, while retail trade lost 30,000 jobs; January and February were revised down.", "sector_offset_revisions"),
    "2017-05": ("Health care and mining grew; many large sectors were little changed. March and April were revised down by 66,000 combined.", "sector_offset_revisions"),
    "2017-08": ("Manufacturing, construction, professional/technical services, health care and mining gained jobs; gains were broadly near recent trend.", "ordinary_mix"),
    "2017-09": ("BLS said Hurricanes Irma and Harvey likely reduced September payroll employment; food services had a sharp decline.", "explicit_hurricane"),
    "2017-10": ("Restaurant jobs rebounded after the hurricane-related September decline; professional/business services, manufacturing and health care also grew.", "temporary_rebound"),
    "2017-12": ("Health care, construction and manufacturing led gains; full-year payroll growth was slightly lower than 2016.", "ordinary_mix"),
    "2018-03": ("Manufacturing, health care and mining grew, but construction fell 15,000; January/February revisions were 50,000 lower combined.", "sector_offset_revisions"),
    "2018-04": ("Professional/business services, manufacturing, health care and mining gained; most other major industries changed little.", "ordinary_mix"),
    "2018-07": ("Professional/business services, manufacturing, health care and social assistance grew; the total was below the prior 12-month average.", "slower_trend"),
    "2018-09": ("Professional/business services, health care and transportation/warehousing gained; total growth was below the prior 12-month average.", "slower_trend"),
    "2018-11": ("Health care, manufacturing and transportation/warehousing gained; retail and several other sectors were little changed.", "ordinary_mix"),
    "2019-02": ("Construction declined 31,000, partly offsetting January's increase; professional/business services, health care and wholesale trade grew.", "sector_offset"),
    "2019-05": ("Professional/business services and health care rose; most other major industries were little changed. March/April were revised down 75,000 combined.", "sector_offset_revisions"),
    "2019-07": ("Professional/technical services, health care, social assistance and financial activities grew; the total was near the first-half average.", "small_miss"),
    "2019-08": ("Temporary 2020 Census hiring lifted federal jobs by 28,000; health care and financial activities grew while mining fell.", "temporary_government"),
    "2019-09": ("Health care and professional/business services continued to grow; July/August revisions added 45,000 combined.", "ordinary_mix_revisions"),
    "2019-12": ("Retail trade and health care gained jobs while mining declined; 2019's annual payroll gain was below 2018's.", "sector_offset"),
    "2020-03": ("BLS explicitly attributed the sharp decline to COVID-19 effects; leisure/hospitality fell 459,000 as activity shut down.", "pandemic_shock"),
    "2020-09": ("Employment continued recovering from pandemic restrictions, but gains were smaller than in the prior four months; government employment fell sharply.", "pandemic_recovery_slowdown"),
    "2020-11": ("BLS said labor-market improvement had moderated amid COVID-19; the monthly gain was far below earlier recovery months.", "pandemic_recovery_slowdown"),
    "2020-12": ("BLS linked payroll declines to rising COVID-19 cases and containment efforts; leisure/hospitality, private education and government fell.", "pandemic_shock"),
    "2021-01": ("BLS said the labor market continued to reflect the pandemic; modest gains were concentrated in professional/business services and education.", "pandemic_recovery"),
    "2021-04": ("Leisure/hospitality, other services and local-government education gained, while temporary help and couriers/messengers declined; prior months had large revisions.", "pandemic_recovery_mixed"),
    "2021-05": ("Leisure/hospitality, education and health care gained; total employment remained 7.6 million below its February 2020 level.", "pandemic_recovery"),
    "2021-08": ("Growth slowed sharply; retail employment declined and leisure/hospitality showed little change, while several goods/service sectors gained.", "pandemic_recovery_slowdown"),
    "2021-09": ("Leisure/hospitality, professional/business services, retail and transportation grew, but public education declined; no single cause was named.", "sector_offset"),
    "2021-11": ("Professional/business services, transportation, construction and manufacturing gained, while retail trade declined.", "ordinary_mix"),
    "2021-12": ("Leisure/hospitality, professional/business services, manufacturing, construction and transportation grew; employment was still recovering from the pandemic.", "pandemic_recovery"),
    "2022-03": ("Leisure/hospitality, professional/business services, retail and manufacturing continued to grow; first-quarter average matched 2021's pace.", "broad_growth_below_expectation"),
    "2023-06": ("Government, health care, social assistance and construction continued trending up; April/May were revised down 110,000 combined.", "ordinary_mix_revisions"),
    "2023-07": ("Health care, social assistance, financial activities and wholesale trade gained; total growth was below the prior 12-month average, with downward revisions.", "slower_trend_revisions"),
    "2023-10": ("BLS explicitly said manufacturing employment declined due to strike activity; health care, government and social assistance gained.", "explicit_strike"),
    "2024-04": ("Health care, social assistance and transportation/warehousing gained, but total growth was below the prior 12-month average.", "slower_trend"),
    "2024-07": ("Health care, construction and transportation/warehousing grew; information lost jobs and May/June were revised down 29,000 combined.", "sector_offset_revisions"),
    "2024-08": ("Construction and health care gained, but health-care growth was about half its prior-year monthly average; June/July were revised down 86,000 combined.", "slower_trend_revisions"),
    "2024-10": ("Manufacturing declined due to strike activity and temporary help services fell; BLS said hurricanes likely affected some industries but could not quantify the national effect.", "strike_and_hurricanes"),
    "2025-01": ("Health care, retail and social assistance gained while mining declined; BLS also applied its annual benchmark and seasonal revisions.", "ordinary_mix_revisions"),
    "2025-02": ("Health care, finance, transportation/warehousing and social assistance gained while federal government fell; December/January revisions nearly offset.", "sector_offset"),
    "2025-07": ("BLS described little change since April; health care/social assistance grew while federal government continued to lose jobs. May/June were revised down 258,000 combined.", "slower_trend_revisions"),
    "2025-08": ("Health-care gains were partly offset by losses in federal government and mining; BLS described little change since April.", "sector_offset"),
    "2025-10": ("October's first payroll estimate was published late with November on December 16 after the shutdown. BLS said collection periods were extended and it could not precisely quantify the shutdown's impact on October/November payroll estimates.", "shutdown_delayed_release"),
    "2025-12": ("Food services, health care and social assistance grew while retail trade fell; 2025 average monthly payroll growth was 49,000 versus 168,000 in 2024.", "slower_trend"),
    "2026-02": ("Health care fell 28,000, with BLS attributing physician-office losses primarily to strikes; information and federal government also declined.", "explicit_strike"),
    "2026-06": ("Leisure/hospitality fell 61,000 due to weaker-than-usual seasonal hiring, partly offset by professional/business services, social assistance and health care.", "seasonal_hiring"),
    "2026-07": ("Local-government education and retail declined while health care grew; May/June were revised down 103,000 combined.", "sector_offset_revisions"),
    "2026-09": ("BLS said all major industries changed little; health-care growth continued but at a slower pace, and July/August were revised down 60,000 combined.", "slower_trend_revisions"),
}


def feature_frame(data: pd.DataFrame) -> pd.DataFrame:
    x = data.copy()
    x["consensus_gap_vs_last_nfp"] = x.current_consensus - x.previous_nfp
    x["consensus_gap_vs_3m_avg"] = x.current_consensus - x.average_previous_3_months
    x["last_nfp_gap_vs_3m_avg"] = x.previous_nfp - x.average_previous_3_months
    x["consensus_change_from_last_month"] = x.current_consensus - x.previous_consensus
    return x


def make_model(config):
    features = EXPANDED_FEATURES if config["feature_set"] == "expanded" else BASE_FEATURES
    prep = FeatureUnion([
        ("values", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("missing", MissingIndicator(features="all")),
    ])
    if config["kind"] == "logistic":
        estimator = LogisticRegression(C=0.1, max_iter=2000,
                                       class_weight=config.get("class_weight"))
    else:
        estimator = lgb.LGBMClassifier(
            objective="binary", num_leaves=config["num_leaves"],
            max_depth=config["max_depth"], min_child_samples=20,
            n_estimators=config["n_estimators"], learning_rate=0.03,
            class_weight=config.get("class_weight"), reg_lambda=1.0,
            max_bin=31, n_jobs=1, random_state=42,
            deterministic=True, force_col_wise=True, verbosity=-1,
        )
    return Pipeline([("features", prep), ("scale", StandardScaler()), ("model", estimator)])


CONFIGS = [
    {"name": "base_lgbm_depth1", "feature_set": "base", "kind": "lgbm", "max_depth": 1, "num_leaves": 2, "n_estimators": 50},
    {"name": "base_lgbm_depth1_balanced", "feature_set": "base", "kind": "lgbm", "max_depth": 1, "num_leaves": 2, "n_estimators": 50, "class_weight": "balanced"},
    {"name": "base_lgbm_depth2_balanced", "feature_set": "base", "kind": "lgbm", "max_depth": 2, "num_leaves": 4, "n_estimators": 50, "class_weight": "balanced"},
    {"name": "expanded_lgbm_depth1", "feature_set": "expanded", "kind": "lgbm", "max_depth": 1, "num_leaves": 2, "n_estimators": 50},
    {"name": "expanded_lgbm_depth1_balanced", "feature_set": "expanded", "kind": "lgbm", "max_depth": 1, "num_leaves": 2, "n_estimators": 50, "class_weight": "balanced"},
    {"name": "expanded_logistic", "feature_set": "expanded", "kind": "logistic"},
    {"name": "expanded_logistic_balanced", "feature_set": "expanded", "kind": "logistic", "class_weight": "balanced"},
]


def get_origins(data, start, end):
    return data.index[data.target_month.between(start, end)].tolist()


def train_rows(data, origin):
    eligible = compact.training_indices(data, origin, "rolling120")
    train = data.loc[eligible]
    return train.loc[train.target_actual.notna() & train.current_consensus.notna()]


def predict(data, origin, config):
    train = train_rows(data, origin)
    if len(train) < 60:
        return None
    y = (train.target_actual.astype(float) < train.current_consensus.astype(float)).astype(int)
    if y.nunique() < 2:
        return None
    xdata = feature_frame(data)
    features = EXPANDED_FEATURES if config["feature_set"] == "expanded" else BASE_FEATURES
    model = make_model(config)
    model.fit(xdata.loc[train.index, features].astype(float), y)
    row = xdata.loc[[origin], features].astype(float)
    class_index = list(model.named_steps["model"].classes_).index(1)
    return float(model.predict_proba(row)[0, class_index])


def score(rows, threshold=0.5):
    frame = pd.DataFrame(rows)
    if frame.empty:
        return {"months": 0}
    y = frame.actual_below.to_numpy(dtype=int)
    p = frame.probability_below.to_numpy(dtype=float)
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    auc = float(roc_auc_score(y, p)) if np.unique(y).size == 2 else None
    ap = float(average_precision_score(y, p)) if np.unique(y).size == 2 else None
    return {
        "months": int(len(y)), "actual_below": int(y.sum()),
        "predicted_below": int(pred.sum()), "threshold": float(threshold),
        "accuracy_pct": round(100 * float(accuracy_score(y, pred)), 2),
        "balanced_accuracy_pct": round(100 * float(balanced_accuracy_score(y, pred)), 2),
        "below_precision_pct": round(100 * float(precision_score(y, pred, zero_division=0)), 2),
        "below_recall_pct": round(100 * float(recall_score(y, pred, zero_division=0)), 2),
        "below_f1_pct": round(100 * float(f1_score(y, pred, zero_division=0)), 2),
        "specificity_pct": round(100 * float(tn / max(1, tn + fp)), 2),
        "brier_score": round(float(brier_score_loss(y, p)), 4),
        "roc_auc": round(auc, 4) if auc is not None else None,
        "average_precision": round(ap, 4) if ap is not None else None,
        "confusion": {"true_not_below": int(tn), "false_below_alarm": int(fp),
                      "missed_below": int(fn), "caught_below": int(tp)},
    }


def choose_threshold(rows):
    best = None
    for threshold in np.arange(0.10, 0.901, 0.01):
        result = score(rows, float(threshold))
        key = (result["balanced_accuracy_pct"], result["below_recall_pct"],
               result["below_precision_pct"], -abs(float(threshold) - 0.5))
        if best is None or key > best[0]:
            best = (key, float(threshold), result)
    return best[1], best[2]


def make_review_ledger(connection):
    raw = pd.read_sql_query(
        "SELECT target_month, release_date, current_consensus, target_actual "
        "FROM nfp_training WHERE target_month >= '2016-10' "
        "AND target_actual < current_consensus ORDER BY target_month", connection)
    if len(raw) != len(REVIEW_NOTES):
        raise RuntimeError(f"Reviewed {len(REVIEW_NOTES)} months but database has {len(raw)} strict below months")
    output = []
    for row in raw.to_dict(orient="records"):
        month = row["target_month"]
        release_date = row["release_date"]
        release_row = connection.execute(
            "SELECT source_url,status FROM nfp_release_calendar WHERE target_month=?", (month,)
        ).fetchone()
        url = release_row[0] if release_row else None
        notes, pattern = REVIEW_NOTES[month]
        output.append({
            "target_month": month, "release_date": release_date,
            "consensus_thousands": float(row["current_consensus"]),
            "first_release_actual_thousands": float(row["target_actual"]),
            "surprise_thousands": float(row["target_actual"] - row["current_consensus"]),
            "direction": "below", "review_pattern": pattern,
            "bls_release_review": notes, "bls_archived_release": url,
            "release_calendar_status": release_row[1] if release_row else "missing",
            "training_label_status": "consensus vintage not independently certified",
        })
    return pd.DataFrame(output)


def main():
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite {OUTPUT}; choose a fresh output directory.")
    with sqlite3.connect(DB) as connection:
        raw = pd.read_sql_query("SELECT * FROM nfp_training ORDER BY target_month", connection)
        data, *_ = compact.build_inputs(connection, raw)
        ledger = make_review_ledger(connection)
    xdata = feature_frame(data)
    eligible = data.loc[data.target_actual.notna() & data.current_consensus.notna()]
    rolling120 = eligible.tail(120)
    val_ids = get_origins(data, "2021-01", "2023-12")
    test_ids = get_origins(data, "2024-01", "2026-12")
    validation = {}
    test = {}
    for config in CONFIGS:
        val_rows, test_rows = [], []
        for origin in val_ids:
            probability = predict(data, origin, config)
            if probability is None:
                continue
            row = data.loc[origin]
            val_rows.append({"target_month": row.target_month,
                             "actual_below": int(float(row.target_actual) < float(row.current_consensus)),
                             "probability_below": probability})
        threshold, val_metrics = choose_threshold(val_rows)
        for origin in test_ids:
            probability = predict(data, origin, config)
            if probability is None:
                continue
            row = data.loc[origin]
            test_rows.append({"target_month": row.target_month,
                              "actual_below": int(float(row.target_actual) < float(row.current_consensus)),
                              "probability_below": probability})
        validation[config["name"]] = {"threshold": threshold,
                                      "metrics_at_selected_threshold": val_metrics,
                                      "rows": val_rows}
        test[config["name"]] = {"threshold": threshold,
                                 "metrics_at_selected_threshold": score(test_rows, threshold),
                                 "metrics_at_0_50": score(test_rows, 0.5),
                                 "rows": test_rows}

    selected = max(CONFIGS, key=lambda c: (
        validation[c["name"]]["metrics_at_selected_threshold"]["balanced_accuracy_pct"],
        validation[c["name"]]["metrics_at_selected_threshold"]["below_recall_pct"],
        validation[c["name"]]["metrics_at_selected_threshold"]["below_precision_pct"],
        -CONFIGS.index(c),
    ))
    selected_name = selected["name"]
    threshold = validation[selected_name]["threshold"]
    selected_test = test[selected_name]["rows"]

    OUTPUT.mkdir(parents=True)
    ledger.to_csv(OUTPUT / "below_consensus_report_review.csv", index=False)
    predictions = []
    for model_name, result in test.items():
        for row in result["rows"]:
            for threshold_name, th in [("0.50", 0.5), ("validation_selected", result["threshold"])]:
                predictions.append({"model": model_name, "target_month": row["target_month"],
                                    "actual_below": row["actual_below"],
                                    "probability_below": row["probability_below"],
                                    "threshold_type": threshold_name, "threshold": th,
                                    "direction_call": "below" if row["probability_below"] >= th else "not_below"})
    pd.DataFrame(predictions).to_csv(OUTPUT / "walkforward_test_predictions.csv", index=False)

    # Train the chosen classifier on the latest rolling window and keep a local
    # research artifact. It is intentionally not imported by the dashboard.
    final_y = (rolling120.target_actual.astype(float) < rolling120.current_consensus.astype(float)).astype(int)
    final_features = EXPANDED_FEATURES if selected["feature_set"] == "expanded" else BASE_FEATURES
    final_model = make_model(selected)
    final_model.fit(xdata.loc[rolling120.index, final_features].astype(float), final_y)
    import joblib
    joblib.dump({"model": final_model, "config": selected, "features": final_features,
                 "probability_threshold_below": threshold,
                 "first_training_month": str(rolling120.target_month.min()),
                 "last_training_month": str(rolling120.target_month.max()),
                 "status": "research only; not point-in-time certified or dashboard-integrated"},
                OUTPUT / "below_consensus_candidate.joblib")

    # Provide a complete per-month review ledger in human-readable form as well.
    categories = ledger.review_pattern.value_counts().to_dict()
    lines = [
        "# Below-consensus NFP: report review and classifier research",
        "",
        "## Scope and label",
        "",
        "Reviewed every strict below-consensus month in the model's 120-month window (October 2016–September 2026): 49 months. The target is first-release payroll change < the stored same-month consensus. Exact ties would be a separate neutral outcome; this window has none.",
        "",
        "BLS's archived first-release narratives were checked month by month. The full ledger with actual, consensus, surprise, the BLS report link, and a plain-language report summary is `below_consensus_report_review.csv`. These report explanations were reviewed after the fact and are not model features.",
        "",
        "## Patterns in the BLS reports",
        "",
        "- Most misses are ordinary forecast errors: NFP still rose, but growth was slower than the consensus. BLS usually lists which industries gained or lost rather than explaining why the market's consensus was too high.",
        "- Several misses have explicit exceptional context: BLS tied September 2017's payroll fall to Hurricanes Irma/Harvey; October 2023 and October 2024 manufacturing weakness to strike activity; March/December 2020 to COVID-19; February 2026 physician-office losses to strikes; and October 2025 to delayed collection during the federal shutdown.",
        "- Revisions are material context, but revisions published alongside a report happen after the target payroll has already been estimated. They cannot be treated as a pre-release predictor for that same month's first print.",
        "- A recurring general pattern is slowing trend / offsets across sectors; it is too broad to act as a reliable direction rule on its own.",
        "- In the stored 49 below cases, actual payrolls were still positive in 43 months; only 6 were job losses. Twelve misses were within 25,000 jobs, while 15 were at least 100,000 below consensus. The target is about beating an estimate, not whether the economy added jobs.",
        "",
        "Representative official reports checked:",
        "",
        "- [September 2017: BLS described a likely hurricane reduction in payroll employment](https://www.bls.gov/news.release/archives/empsit_10062017.htm)",
        "- [October 2023: BLS attributed manufacturing declines to strike activity](https://www.bls.gov/news.release/archives/empsit_11032023.htm)",
        "- [October 2024: BLS reported strike-related manufacturing losses and said hurricane effects could not be quantified nationally](https://www.bls.gov/news.release/archives/empsit_11012024.htm)",
        "- [October and November 2025: BLS documented delayed publication and extended collection during the shutdown](https://www.bls.gov/news.release/archives/empsit_12162025.htm)",
        "- [February 2026: BLS linked physician-office job losses to strike activity](https://www.bls.gov/news.release/archives/empsit_03062026.htm)",
        "- [June 2026: BLS cited weaker-than-usual seasonal hiring in leisure and hospitality](https://www.bls.gov/news.release/archives/empsit_07022026.htm)",
        "- [BLS Employment Situation archive: all monthly releases](https://www.bls.gov/bls/news-release/empsit.htm)",
        "",
        "Review-pattern counts (labels are a rough grouping of BLS narrative, not a causal model):",
        "",
    ]
    lines += [f"- `{name}`: {count}" for name, count in sorted(categories.items())]
    lines += [
        "",
        "## Walk-forward training",
        "",
        "The classifier target was changed for this research run to `1 = first release below same-month consensus` and `0 = at/above`. At each origin the model used only the previous rolling 120 eligible months. Settings/features were selected on 2021–2023 validation; 2024–September 2026 is reported as a diagnostic period that has been inspected in earlier project work, so it is not an untouched test.",
        "",
        f"Selected candidate: `{selected_name}`, probability-below threshold `{threshold:.2f}`. Validation metrics: `{json.dumps(validation[selected_name]['metrics_at_selected_threshold'])}`. Diagnostic metrics at the validation-selected threshold: `{json.dumps(test[selected_name]['metrics_at_selected_threshold'])}`. Diagnostic metrics at 0.50: `{json.dumps(test[selected_name]['metrics_at_0_50'])}`.",
        "",
        "The 33-month diagnostic contains 14 strict below outcomes. The latest rolling training window contains 49 below and 71 above outcomes; imbalance is modest. The main failure is weak/noisy separation and threshold calibration, not a severe class-count imbalance.",
        "",
        "## Data and deployment limits",
        "",
        "- Historical consensus snapshots and several input vintages are not independently certified at the live forecast cutoff. The accuracy numbers are conditional on the stored dataset, not a verified real-time replay.",
        "- October 2025 is especially unusual: BLS published October's first payroll estimate late with November on December 16. BLS says collection windows were extended and that the shutdown's payroll impact could not be precisely quantified. The local release calendar correctly associates this row with the combined release, but its consensus timing needs separate provenance validation.",
        "- The classifier artifact is stored for research. It is not wired into the dashboard or promoted. A small, previously inspected diagnostic is not evidence that the model can reliably identify the next below-consensus report.",
        "- BLS sector narratives describe components of the final estimate. Feeding them into a forecast of that same release would be target leakage; only separately timestamped pre-release evidence about likely sector changes could be used.",
        "",
        "## Files",
        "",
        "- `below_consensus_report_review.csv`: all 49 reviewed below outcomes and BLS links.",
        "- `walkforward_test_predictions.csv`: monthly probabilities and calls for the diagnostic months.",
        "- `summary.json`: configurations and validation/diagnostic metrics.",
        "- `below_consensus_candidate.joblib`: selected fitted candidate, research only.",
    ]
    (OUTPUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    val_summary = {name: {"threshold": value["threshold"],
                          "metrics_at_selected_threshold": value["metrics_at_selected_threshold"]}
                   for name, value in validation.items()}
    test_summary = {name: {"threshold": value["threshold"],
                           "metrics_at_selected_threshold": value["metrics_at_selected_threshold"],
                           "metrics_at_0_50": value["metrics_at_0_50"]}
                    for name, value in test.items()}
    summary = {
        "target": "1 = first-release NFP strictly below same-month stored consensus",
        "history_window": {"rows": int(len(rolling120)),
                           "first_month": str(rolling120.target_month.min()),
                           "last_month": str(rolling120.target_month.max()),
                           "below": int(final_y.sum()), "not_below": int(len(final_y) - final_y.sum())},
        "reviewed_below_months": int(len(ledger)),
        "validation_period": "2021-01 through 2023-12",
        "diagnostic_period": "2024-01 through 2026-09 (previously inspected; not untouched)",
        "selected_candidate": selected,
        "selected_validation_threshold": threshold,
        "validation": val_summary,
        "diagnostic": test_summary,
        "baselines": {
            "always_not_below_diagnostic": score([{"actual_below": r["actual_below"], "probability_below": 0.0} for r in selected_test], 0.5),
            "always_below_diagnostic": score([{"actual_below": r["actual_below"], "probability_below": 1.0} for r in selected_test], 0.5),
        },
        "status": "research only; no promotion; historical consensus/source vintages are not point-in-time certified",
        "artifact": str(OUTPUT / "below_consensus_candidate.joblib"),
    }
    (OUTPUT / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected_candidate": selected_name,
                      "threshold": threshold,
                      "validation": validation[selected_name]["metrics_at_selected_threshold"],
                      "diagnostic_selected_threshold": test[selected_name]["metrics_at_selected_threshold"],
                      "diagnostic_0_5": test[selected_name]["metrics_at_0_50"],
                      "baselines": summary["baselines"],
                      "reviewed_months": len(ledger), "output": str(OUTPUT)}, indent=2))


if __name__ == "__main__":
    main()
