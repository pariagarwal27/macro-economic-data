"""Chronological residual correction, conditional on historical source vintages."""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from rebuild_nfp_direction import ROOT, prepare_history, training_rows

FEATURES = ["recent_beat_rate", "recent_bias", "payroll_trend", "current_consensus",
            "consensus_vs_trend", "ism_services_employment_latest"]


def main():
    history, *_ = prepare_history(ROOT / "data/databases/nfp_new.sqlite3")
    scores = pd.read_csv(ROOT / "results/agreement_correction_replay.csv")
    for i, row in history.iterrows():
        prior = training_rows(history, row)
        recent = prior.tail(12)
        if len(recent) == 12:
            surprise = recent.target_actual - recent.current_consensus
            history.loc[i, ["recent_beat_rate", "recent_bias", "payroll_trend"]] = [
                (surprise > 0).mean(), surprise.median(), recent.target_actual.median()]
    forecasts = []
    for i, row in history.iterrows():
        train = training_rows(history, row).dropna(subset=["recent_beat_rate"])
        if len(train) < 60 or pd.isna(row.target_actual) or pd.isna(row.current_consensus):
            continue
        model = make_pipeline(SimpleImputer(strategy="median"), RobustScaler(),
                              LogisticRegression(C=.25))
        model.fit(train[FEATURES], train.target_actual > train.current_consensus)
        probability = model.predict_proba(history.loc[[i], FEATURES])[0, 1]
        forecasts.append((row.target_month, row.release_date, probability,
                          row.target_actual > row.current_consensus, train.release_date.max()))
    predictions = pd.DataFrame(forecasts, columns=["month","published","regime_beat","beat","latest_train"])
    calibration = predictions[predictions.published < scores.releaseDate.min()]
    # Choose separate directional confidence gates from historical precision,
    # requiring ten examples and 2/3 correct; otherwise abstain in that direction.
    thresholds = {}
    for beat in (True, False):
        confidence = calibration.regime_beat if beat else 1-calibration.regime_beat
        thresholds[beat] = 2.
        for threshold in (.55, .60, .65, .70, .75):
            subset = calibration[confidence >= threshold]
            if len(subset) >= 10 and (subset.beat == beat).mean() >= 2/3:
                thresholds[beat] = threshold
                break
    d = scores.merge(predictions, on="month", validate="one_to_one")
    assert len(d) == len(scores) and (d.latest_train < d.releaseDate).all()
    assert (d.beat == (d.actual == "Beat")).all()
    eligible = d.filtered.eq(d.corrected) & d.agreement
    d["residual_call"] = d.corrected
    d.loc[eligible & (d.regime_beat >= thresholds[True]), "residual_call"] = "Beat"
    d.loc[eligible & (1-d.regime_beat >= thresholds[False]), "residual_call"] = "Miss"
    # A separate simple benchmark infers the prevailing direction from the last
    # twelve known outcomes, requiring a two-thirds majority before overriding.
    d = d.merge(history[["target_month","recent_beat_rate"]], left_on="month", right_on="target_month",validate="one_to_one")
    d["majority_call"] = d.corrected
    d.loc[eligible & (d.recent_beat_rate >= 2/3), "majority_call"] = "Beat"
    d.loc[eligible & (d.recent_beat_rate <= 1/3), "majority_call"] = "Miss"
    print("Calibration:",len(calibration), thresholds)
    for name in ("corrected", "residual_call", "majority_call"):
        ok = d[name] == d.actual
        assert (d.loc[~eligible,name] == d.loc[~eligible,"corrected"]).all()
        print(name,int(ok.sum()),ok.groupby(d.actual).sum().to_dict(),"later",int(ok[d.month >= "2024-01"].sum()))
        print(d.loc[d[name]!=d.corrected, ["month","actual",name]].to_string(index=False))
    d.to_csv(ROOT / "results/residual_regime_correction.csv",index=False)


if __name__ == "__main__":
    main()
