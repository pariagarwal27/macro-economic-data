"""Exploratory claims filter for saved chronological NFP hybrid overrides."""
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler
from sklearn.linear_model import LogisticRegression
from rebuild_nfp_direction import ROOT, prepare_history, training_rows, origin_cutoff

CLAIMS = ["initial_claims_4week_change", "continuing_claims_4week_change"]


def main():
    history, *_ = prepare_history(ROOT / "data/databases/nfp_new.sqlite3")
    saved = pd.read_csv(ROOT / "results/analog_lgbm_hybrid_replay.csv")
    overrides = saved[saved["rolling"] != saved.frozen]
    first = history.set_index("target_month", drop=False).loc[overrides.iloc[0].month]
    train = training_rows(history, first).dropna(subset=CLAIMS)
    model = make_pipeline(RobustScaler(), LogisticRegression(C=1))
    model.fit(train[CLAIMS], train.target_actual <= train.current_consensus)
    # Keep a proposed Miss when claims indicate more downside risk than flat claims.
    neutral = model.predict_proba(pd.DataFrame([[0., 0.]], columns=CLAIMS))[0, 1]
    data = saved.merge(history[["target_month", "target_actual", "current_consensus", *CLAIMS]],
                       left_on="month", right_on="target_month", validate="one_to_one")
    assert len(data) == len(saved) and not data.month.duplicated().any()
    assert ((data.actual == "Miss") == (data.target_actual <= data.current_consensus)).all()
    data["filtered"] = data["rolling"]
    data["rising_initial_only"] = data["rolling"]
    for i, row in data[data["rolling"] != data.frozen].iterrows():
        assert row.releaseDate >= overrides.iloc[0].releaseDate
        if row[CLAIMS].isna().any():
            continue  # Preserve the original call when claims evidence is incomplete.
        risk = model.predict_proba(data.loc[[i], CLAIMS])[0, 1]
        data.loc[i, "claims_risk_minus_flat"] = risk - neutral
        if risk <= neutral:
            data.loc[i, "filtered"] = row.frozen
        if row[CLAIMS[0]] <= 0:
            data.loc[i, "rising_initial_only"] = row.frozen
    data.to_csv(ROOT / "results/claims_override_filter.csv", index=False)
    print("Fit:", len(train), "through", train.release_date.max(), "cutoff", origin_cutoff(first))
    print("Scaled coefficients", model[-1].coef_, "neutral", neutral)
    print(data[data["rolling"] != data.frozen][["month","actual", *CLAIMS,"claims_risk_minus_flat","filtered"]])
    for period in (data, data[data.releaseDate >= overrides.iloc[0].releaseDate]):
        for name in ("frozen","rolling","filtered","rising_initial_only"):
            hit = period[name] == period.actual
            print(len(period), name, int(hit.sum()), hit.groupby(period.actual).sum().to_dict())


if __name__ == "__main__":
    main()
