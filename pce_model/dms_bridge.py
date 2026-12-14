"""Cleveland Fed DMS-style aggregate CPI-to-PCE bridge benchmark.

This is the CPI-available state of the Cleveland Fed nowcasting approach,
implemented as an aggregate rolling OLS bridge. It is not the complete DMS
system, which also uses other data states and additional headline components.
All monthly changes are percent, seasonally adjusted, and use revised history.
"""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import numpy as np
import pandas as pd

from backtest import bea_table, monthly_growth

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "dms_bridge_results"
TEST_START = pd.Timestamp("2019-01-01")
ROLLING_MONTHS = 24
FALLBACK_MONTHS = 12


def read_fred(series_id):
    frame = pd.read_csv(DATA / f"{series_id}.csv", parse_dates=[0])
    return pd.Series(pd.to_numeric(frame[series_id], errors="coerce").to_numpy(),
                     index=pd.DatetimeIndex(frame.iloc[:, 0]), name=series_id).asfreq("MS")


def one_decimal(value):
    return int((Decimal(str(float(value))) * 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def bridge_forecast(x, y, date):
    """Forecast y_t from x_t using the prior 24 paired months; use 12m mean if unavailable."""
    prior_months = pd.date_range(end=date - pd.offsets.MonthBegin(1), periods=ROLLING_MONTHS, freq="MS")
    x_hist, y_hist = x.reindex(prior_months), y.reindex(prior_months)
    x_now = x.get(date, np.nan)
    if (np.isfinite(x_now) and x_hist.notna().all() and y_hist.notna().all()):
        design = np.column_stack([np.ones(ROLLING_MONTHS), x_hist.to_numpy(dtype=float)])
        intercept, slope = np.linalg.lstsq(design, y_hist.to_numpy(dtype=float), rcond=None)[0]
        return float(intercept + slope * x_now), "rolling24_cpi_pce_ols", float(intercept), float(slope)

    fallback_months = pd.date_range(end=date - pd.offsets.MonthBegin(1), periods=FALLBACK_MONTHS, freq="MS")
    y_fallback = y.reindex(fallback_months)
    if y_fallback.notna().all():
        return float(y_fallback.mean()), "trailing12_pce_mean_fallback", np.nan, np.nan
    return np.nan, "unavailable", np.nan, np.nan


def score(frame):
    rows = []
    for (target, model), group in frame.groupby(["target", "model"]):
        pred_print = group.prediction.map(one_decimal)
        actual_print = group.actual.map(one_decimal)
        rows.append({
            "target": target,
            "model": model,
            "correct": int((pred_print == actual_print).sum()),
            "n": int(len(group)),
            "exact_accuracy_pct": 100 * float((pred_print == actual_print).mean()),
            "mae_pp": float((group.prediction - group.actual).abs().mean()),
        })
    return pd.DataFrame(rows).sort_values(["target", "model"])


def main():
    OUT.mkdir(exist_ok=True)
    pce_levels = bea_table("U20404")
    targets = {
        "headline": (1, "CPIAUCSL"),
        "core": (374, "CPILFESL"),
    }
    baseline = pd.read_csv(ROOT / "component_selection_results" / "scored_predictions.csv")
    baseline = baseline[baseline.model.isin(["component_selected", "source_cleanup_only", "current_model"])]
    baseline = baseline[baseline.date >= TEST_START.strftime("%Y-%m-%d")].copy()
    baseline["date"] = pd.to_datetime(baseline.date)
    baseline = baseline[["date", "target", "prediction", "actual", "model"]]

    forecasts = []
    for target, (line, cpi_id) in targets.items():
        y = monthly_growth(pce_levels[line])
        x = monthly_growth(read_fred(cpi_id))
        target_dates = sorted(baseline.loc[baseline.target == target, "date"].unique())
        for date in target_dates:
            prediction, method, intercept, slope = bridge_forecast(x, y, pd.Timestamp(date))
            actual_rows = baseline.loc[(baseline.target == target) & (baseline.date == date)]
            if actual_rows.empty:
                raise ValueError(f"No matched baseline actual for {target} {date:%Y-%m}")
            actual = float(actual_rows.iloc[0].actual)
            forecasts.append({
                "date": pd.Timestamp(date).strftime("%Y-%m-%d"), "target": target,
                "prediction": prediction, "actual": actual, "model": "dms_cpi_bridge",
                "method": method, "cpi_series": cpi_id,
                "regression_intercept": intercept, "regression_cpi_slope": slope,
                "training_window_months": ROLLING_MONTHS if method == "rolling24_cpi_pce_ols" else FALLBACK_MONTHS,
                "latest_training_month": (pd.Timestamp(date) - pd.offsets.MonthBegin(1)).strftime("%Y-%m-%d"),
            })

    dms = pd.DataFrame(forecasts)
    if dms.prediction.isna().any():
        raise ValueError("DMS bridge produced unavailable matched forecasts")
    dms_base = dms[["date", "target", "prediction", "actual", "model"]].copy()
    dms_base["date"] = pd.to_datetime(dms_base.date)
    scored_input = pd.concat([baseline, dms_base], ignore_index=True)
    accuracy = score(scored_input)
    accuracy.to_csv(OUT / "accuracy.csv", index=False)
    dms.to_csv(OUT / "dms_predictions.csv", index=False)
    scored_input.to_csv(OUT / "matched_predictions.csv", index=False)

    exact = scored_input.copy()
    exact["correct"] = [one_decimal(p) == one_decimal(a) for p, a in zip(exact.prediction, exact.actual)]
    both = exact.pivot(index="date", columns=["target", "model"], values="correct")
    pair_rows = []
    for target in targets:
        a = exact[exact.target.eq(target)].pivot(index="date", columns="model", values="correct")
        for benchmark in ["component_selected", "source_cleanup_only", "current_model"]:
            pair_rows.append({
                "target": target, "benchmark": benchmark,
                "candidate": "dms_cpi_bridge",
                "candidate_correct": int(a["dms_cpi_bridge"].sum()),
                "benchmark_correct": int(a[benchmark].sum()),
                "rescued": int((a["dms_cpi_bridge"] & ~a[benchmark]).sum()),
                "spoiled": int((~a["dms_cpi_bridge"] & a[benchmark]).sum()),
                "n": int(len(a)),
            })
    pd.DataFrame(pair_rows).to_csv(OUT / "paired_exact_comparison.csv", index=False)
    both_rows = []
    for model in scored_input.model.unique():
        wide = exact.loc[exact.model.eq(model)].pivot(index="date", columns="target", values="correct")
        both_rows.append({"model": model, "both_correct": int((wide.headline & wide.core).sum()), "n": len(wide)})
    pd.DataFrame(both_rows).to_csv(OUT / "both_correct.csv", index=False)

    n_methods = dms.groupby(["target", "method"]).size().rename("n").reset_index()
    report = f"""# Cleveland Fed DMS CPI bridge comparison

## Results

Backtest months are matched exactly to the existing component-selected benchmark (2019 onward; {len(dms) // 2} months per target). Exact accuracy means the forecast and BEA actual round to the same one-decimal monthly percent change using round-half-up.

{accuracy.to_markdown(index=False, floatfmt='.4f')}

### Matched exact-accuracy comparison

{pd.DataFrame(pair_rows).to_markdown(index=False)}

### Both headline and core correct

{pd.DataFrame(both_rows).to_markdown(index=False)}

## Implemented method

For each target, the CPI-available state maps current-month seasonally adjusted CPI monthly inflation to the same-month BEA PCE monthly inflation using ordinary least squares with an intercept and the preceding {ROLLING_MONTHS} calendar months. The regression is refit each month and excludes the target-month PCE outcome. If current CPI or the full paired training window is unavailable, the fallback is the arithmetic mean of the preceding {FALLBACK_MONTHS} PCE monthly inflation observations. Model inputs are headline CPI/CPIAUCSL for headline PCE and core CPI/CPILFESL for core PCE.

This is the documented CPI-to-PCE bridge state in the Cleveland Fed Dynamic Model Selection nowcast. It is a focused benchmark, not the complete DMS model: the headline DMS specification also has food, gasoline, and information-availability states. The paper's 24-month bridge window and 12-month moving-average fallback were kept fixed; no test-period tuning was applied.

## Interpretation and limits

The CPI bridge is evaluated against the same latest-revised BEA targets and dates as the project benchmark. CPI is assumed available for the target month, as in the existing timing proxy. The data files do not contain original release vintages, so these results are not a real-time release-accuracy estimate. This benchmark does not replace category-level CPI/PPI forecasting or BEA expenditure-share Fisher aggregation.

Sources: Cleveland Fed, [Working Paper 24-06, Nowcasting Inflation](https://www.clevelandfed.org/publications/working-paper/wp-2406-nowcasting-inflation); [technical FAQ](https://www.clevelandfed.org/-/media/project/clevelandfedtenant/clevelandfedsite/indicators-and-data/inflation-nowcasting/nowcasting_faqs.pdf).

Fallback counts:

{n_methods.to_markdown(index=False)}
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(accuracy.to_string(index=False))
    print("Saved DMS bridge forecasts and matched comparison to", OUT)


if __name__ == "__main__":
    main()
