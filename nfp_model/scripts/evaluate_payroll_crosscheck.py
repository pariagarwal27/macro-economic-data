"""Audit all 43/58 model failures and test a prior-only independent payroll estimate."""
import numpy as np
import pandas as pd
from sklearn.linear_model import HuberRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler
from sklearn.impute import SimpleImputer
from rebuild_nfp_direction import ROOT, prepare_history, training_rows

FEATURES = ["adp_current_change", "average_previous_3_months", "previous_nfp",
            "initial_claims_4week_change", "ism_services_employment_latest"]


def main():
    history, *_ = prepare_history(ROOT / "data/databases/nfp_new.sqlite3")
    baseline = pd.read_csv(ROOT / "results/later_adp_breadth_correction.csv")
    predictions = []
    for i, row in history.iterrows():
        if pd.isna(row.target_actual) or pd.isna(row.current_consensus):
            continue
        train = training_rows(history, row)
        if len(train) < 60:
            continue
        # Robust loss limits the influence of pandemic payroll changes.
        model = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                              RobustScaler(), HuberRegressor(alpha=1, max_iter=500))
        model.fit(train[FEATURES], train.target_actual)
        estimate = model.predict(history.loc[[i], FEATURES])[0]
        predictions.append(dict(month=row.target_month, date=row.release_date,
                                crosscheck_latest_train=train.release_date.max(), estimate_k=estimate,
                                surprise_estimate=estimate-row.current_consensus,
                                error_k=row.target_actual-estimate, actual_k=row.target_actual))
    forecasts = pd.DataFrame(predictions)
    d = baseline.merge(forecasts,on="month",validate="one_to_one")
    assert len(d) == len(baseline) and (d.crosscheck_latest_train < d.releaseDate).all()
    assert np.allclose(d.actual_k,d.target_actual) and (d.date == d.releaseDate).all()
    # Learn error bands from forecasts preceding the first benchmark release.
    calibration = forecasts.loc[forecasts.date < d.releaseDate.min(), "error_k"]
    lo, hi = calibration.quantile([.25,.75])
    d["independent"] = np.select([d.surprise_estimate+lo>0, d.surprise_estimate+hi<0],
                                 ["Beat","Miss"],default="Uncertain")
    stages = ["frozen","rolling","filtered","corrected","majority_call","fixed"]
    d["last_change"] = "frozen"
    for before, after in zip(stages,stages[1:]):
        d.loc[d[before]!=d[after],"last_change"] = after
    # Protect all downside calls added by an earlier layer; never identify
    # protected months by whether their eventual forecast was correct.
    eligible = ~((d.frozen == "Beat") & (d.fixed == "Miss"))
    confident = d.independent != "Uncertain"
    for name, mask in (("independent_correction", eligible & confident),
                       ("original_only", eligible & confident & d.last_change.eq("frozen")),
                       ("veto_only", eligible & confident & d.independent.eq(d.frozen) & d.fixed.ne(d.frozen))):
        d[name] = d.fixed.where(~mask,d.independent)
        assert (d.loc[~eligible,name] == d.loc[~eligible,"fixed"]).all()
    # Test a two-sided veto separately: agreement with the original classifier
    # can also cancel a later Miss. Check retained catches empirically.
    veto = confident & d.independent.eq(d.frozen) & d.fixed.ne(d.frozen)
    d["two_sided_veto"] = d.fixed.where(~veto, d.frozen)
    catches = (d.frozen == "Beat") & (d.fixed == "Miss") & (d.actual == "Miss")
    print("Added misses retained", int((d.loc[catches, "two_sided_veto"] == "Miss").sum()), "/", int(catches.sum()))
    # Adapt the interval and location to errors already published at each origin.
    d["recent_error_check"] = d.fixed
    for i, row in d[eligible].iterrows():
        recent = forecasts[(forecasts.date < row.releaseDate) & (forecasts.month < row.month)].tail(12)
        lower, upper = recent.error_k.quantile([.25,.75])
        if row.surprise_estimate + lower > 0:
            d.loc[i,"recent_error_check"] = "Beat"
        elif row.surprise_estimate + upper < 0:
            d.loc[i,"recent_error_check"] = "Miss"
    for name in ("fixed","independent_correction","original_only","veto_only","two_sided_veto","recent_error_check"):
        ok = d[name] == d.actual
        changed = d[name] != d.fixed
        print(name,int(ok.sum()),int(ok[d.month >= "2024-01"].sum()),ok.groupby(d.actual).sum().to_dict(),
              "fixed/lost",int((changed & ok).sum()),int((changed & ~ok).sum()))
        print(d.loc[changed,["month","actual",name]].to_string(index=False))
    print("Prebenchmark calibration",len(calibration),lo,hi)
    print(d.loc[d.fixed!=d.actual,["month","last_change","surprise_estimate","independent"]].to_string(index=False))
    d.to_csv(ROOT/"results/payroll_crosscheck_replay.csv",index=False)


if __name__ == "__main__":
    main()
