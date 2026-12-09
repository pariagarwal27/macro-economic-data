"""Freeze a corroboration model before the first historical agreement flip."""
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler

from rebuild_nfp_direction import ROOT, prepare_history, training_rows

FEATURES = ["previous_surprise", "adp_current_surprise", "adp_vs_consensus", "consensus_vs_trend"]


def replay():
    history, *_ = prepare_history(ROOT / "data/databases/nfp_new.sqlite3")
    calls = pd.read_csv(ROOT / "results/agreement_correction_replay.csv")
    data = calls.merge(history[["target_month", *FEATURES]], left_on="month", right_on="target_month",
                       validate="one_to_one")
    assert len(data) == len(calls)
    flips = data.corrected != data.filtered
    first = data.loc[flips].sort_values("releaseDate").iloc[0]
    origin = history.loc[history.target_month == first.month].iloc[0]
    prior = training_rows(history, origin)
    y = prior.target_actual > prior.current_consensus
    model = make_pipeline(SimpleImputer(strategy="median"), RobustScaler(), LogisticRegression(C=1))
    model.fit(prior[FEATURES], y)
    # Compare against the training beat rate: require independent directional support.
    baseline = y.mean()
    p = model.predict_proba(data.loc[flips, FEATURES])[:, 1]
    data.loc[flips, "confirmation_beat_score"] = p
    supported = ((data.corrected == "Beat") & (data.confirmation_beat_score > baseline)) | (
        (data.corrected == "Miss") & (data.confirmation_beat_score < baseline))
    data["confirmed_call"] = data.corrected.where(~flips | supported, data.filtered)
    data["confirmation_decision"] = "unchanged"
    data.loc[flips, "confirmation_decision"] = supported[flips].map({True:"accept", False:"veto"})
    # A conservative veto needs independent agreement from both feature families.
    opposed = pd.Series(True, index=data.index[flips])
    for family, columns in {"adp": ["adp_current_surprise", "adp_vs_consensus"],
                            "payroll": ["previous_surprise", "consensus_vs_trend"]}.items():
        model.fit(prior[columns], y)
        scores = model.predict_proba(data.loc[flips, columns])[:, 1]
        data.loc[flips, family + "_beat_score"] = scores
        opposed &= ((data.loc[flips, "corrected"].eq("Beat") & (scores < baseline)) |
                    (data.loc[flips, "corrected"].eq("Miss") & (scores > baseline)))
    data["two_family_call"] = data.corrected
    vetoes = opposed.index[opposed]
    data.loc[vetoes, "two_family_call"] = data.loc[vetoes, "filtered"]
    assert (data.loc[~flips, "confirmed_call"] == data.loc[~flips, "corrected"]).all()
    data.to_csv(ROOT / "results/agreement_flip_filter.csv", index=False)
    print("Training rows, last release, base rate:", len(prior), prior.release_date.max(), baseline)
    print(data.loc[flips, ["month","actual","corrected","confirmation_beat_score","confirmation_decision","confirmed_call","two_family_call"]].to_string(index=False))
    for name in ("filtered","corrected","confirmed_call","two_family_call"):
        hit = data[name] == data.actual
        print(name, int(hit.sum()), hit.groupby(data.actual).sum().to_dict())


if __name__ == "__main__":
    replay()
