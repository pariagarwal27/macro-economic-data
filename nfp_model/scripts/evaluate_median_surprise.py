"""Replay a compact median-surprise forecast on the frozen classifier's months."""
import sqlite3

import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import QuantileRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler

from rebuild_nfp_direction import ROOT, origin_cutoff, prepare_history, training_rows

FEATURES = ["adp_vs_consensus", "consensus_vs_trend", "initial_claims_4week_change",
            "continuing_claims_4week_change", "ism_services_employment_latest"]


def main():
    history, *_ = prepare_history(ROOT / "data/databases/nfp_new.sqlite3")
    with sqlite3.connect((ROOT / "data/databases/nfp_new.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        sectors = pd.read_sql_query("SELECT * FROM ces_industry_first_release WHERE sector IN "
                                    "('leisure_hospitality', 'financial')", db)
    added = ["ces_prev_leisure_hospitality", "ces_prev_financial"]
    for idx, row in history.iterrows():
        previous = str(pd.Period(row.target_month, freq="M") - 1)
        eligible = sectors[(sectors.reference_month == previous) &
                           (sectors.release_date < str(origin_cutoff(row).date()))]
        changes = eligible.set_index("sector").change_thousands
        for feature in added:
            history.loc[idx, feature] = changes.get(feature.removeprefix("ces_prev_"), float("nan"))
    benchmark = pd.read_csv(ROOT / "results/unified_main_nfp/last58.csv")
    indexed = history.set_index("target_month", drop=False)
    records = []
    for saved in benchmark.itertuples():
        origin = indexed.loc[saved.month]
        if origin.target_actual != saved.actual or origin.current_consensus != saved.consensus:
            raise ValueError(f"Benchmark mismatch for {saved.month}")
        train = training_rows(history, origin)
        if len(train) < 60:
            raise ValueError(f"Insufficient history for {saved.month}")
        model = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                              RobustScaler(), QuantileRegressor(quantile=.5, alpha=1, solver="highs"))
        model.fit(train[FEATURES], train.target_actual - train.current_consensus)
        surprise = model.predict(indexed.loc[[saved.month], FEATURES])[0]
        expanded = FEATURES + added
        model.fit(train[expanded], train.target_actual - train.current_consensus)
        expanded_surprise = model.predict(indexed.loc[[saved.month], expanded])[0]
        records.append(dict(month=saved.month, training_rows=len(train), predicted_surprise_k=surprise,
                            candidate="Beat" if surprise > 0 else "Miss", frozen=saved.forecast,
                            with_sectors="Beat" if expanded_surprise > 0 else "Miss",
                            both_available=origin[added].notna().all(), actual=saved.actualDirection))
    results = pd.DataFrame(records)
    results.to_csv(ROOT / "results/median_surprise_sector_replay.csv", index=False)
    for name, calls in (("with sectors", results.with_sectors), ("candidate", results.candidate), ("frozen", results.frozen),
                        ("always Beat", pd.Series("Beat", index=results.index))):
        correct = calls == results.actual
        print(name, "correct", int(correct.sum()), "/", len(results),
              "correct by class", correct.groupby(results.actual).sum().to_dict())


if __name__ == "__main__":
    main()
