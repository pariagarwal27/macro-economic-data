"""Conditional replay: correct agreement calls using only earlier agreement outcomes."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ["current_consensus", "initial_claims_4week_change",
            "continuing_claims_4week_change", "votes"]


def corrected_probability(train, origin):
    # Start at the saved LightGBM log odds. Ridge shrinkage limits corrections
    # in the small archive of paired historical model predictions.
    if len(train) < 12:
        return origin.frozen_beat_score
    median = train[FEATURES].median().fillna(0)
    scale = (train[FEATURES].quantile(.75) - train[FEATURES].quantile(.25)).replace(0, 1)
    def design(frame):
        z = ((frame[FEATURES].astype(float).fillna(median) - median) / scale).fillna(0).clip(-3, 3)
        return np.column_stack([np.ones(len(frame)), z])
    x = design(train)
    y = (train.actual == "Beat").to_numpy(float)
    offset = logit(train.frozen_beat_score.clip(.001, .999).to_numpy())
    def objective(beta):
        logits = offset + x @ beta
        return (np.sum(np.logaddexp(0, logits) - y * logits) + 2 * beta @ beta,
                x.T @ (expit(logits) - y) + 4 * beta)
    fit = minimize(objective, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B")
    if not fit.success:
        raise RuntimeError(fit.message)
    return expit(logit(origin.frozen_beat_score) + (design(origin.to_frame().T) @ fit.x).item())


def main():
    d = pd.read_csv(ROOT / "results/claims_override_filter.csv")
    d["agreement"] = d.frozen == d["rolling"]
    d["corrected"] = d.filtered
    d["fixed_2024"] = d.filtered
    split = d.loc[d.month >= "2024-01", "releaseDate"].min()
    fixed = d[d.agreement & (d.releaseDate < split)]
    for i, row in d[d.agreement].iterrows():
        prior = d[d.agreement & (d.releaseDate < row.releaseDate)]
        probability = corrected_probability(prior, row)
        d.loc[i, "prior_agreements"] = len(prior)
        d.loc[i, "corrected_beat_probability"] = probability
        d.loc[i, "corrected"] = "Beat" if probability >= .5 else "Miss"
        if row.releaseDate >= split:
            d.loc[i, "fixed_2024"] = "Beat" if corrected_probability(fixed, row) >= .5 else "Miss"
    assert (d.loc[~d.agreement, "corrected"] == d.loc[~d.agreement, "filtered"]).all()
    d.to_csv(ROOT / "results/agreement_correction_replay.csv", index=False)
    for sample in (d, d[d.releaseDate >= split]):
        for name in ("filtered", "corrected", "fixed_2024"):
            if name == "fixed_2024" and len(sample) == len(d):
                continue
            ok = sample[name] == sample.actual
            print(len(sample), name, ok.groupby(sample.actual).sum().to_dict(), int(ok.sum()))
    print(d.loc[d.filtered != d.corrected, ["month","actual","filtered","corrected"]].to_string(index=False))


if __name__ == "__main__":
    main()
