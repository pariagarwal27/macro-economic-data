"""Fit an override table on historical LightGBM Beat calls and test on later releases.

The source scores are saved chronological predictions. The last 58 months have
been inspected previously, so both the rolling and fixed-split tests are exploratory.
"""
from pathlib import Path
import numpy as np
import pandas as pd

RESULTS = Path(__file__).resolve().parents[1] / "results"


def fit_override_table(prior):
    beats = prior[prior.frozen == "Beat"]
    # Shrink each sparse vote count toward the historical error rate of Beat calls.
    base_rate = ((beats.actual == "Miss").sum() + 1) / (len(beats) + 2)
    counts = beats.groupby("votes").actual.agg(n="size", misses=lambda s: (s == "Miss").sum())
    counts["miss_probability"] = (counts.misses + 4 * base_rate) / (counts.n + 4)
    return counts


def predict(row, table):
    if row.frozen == "Beat" and row.votes in table.index:
        bucket = table.loc[row.votes]
        if bucket.n >= 4 and bucket.miss_probability > .5:
            return "Miss"
    return row.frozen


def main():
    scores = pd.read_csv(RESULTS / "miss_regime_replay.csv")
    benchmark = pd.read_csv(RESULTS / "unified_main_nfp/last58.csv")
    data = scores.merge(benchmark[["month", "releaseDate", "actualDirection", "score"]],
                        on="month", validate="one_to_one").sort_values("releaseDate", kind="stable")
    assert len(data) == len(scores) == len(benchmark)
    assert (data.actual == data.actualDirection).all() and np.allclose(data.score, data.frozen_beat_score)
    data["votes"] = (data.analog_score * 11).round().astype(int)
    assert np.allclose(data.votes / 11, data.analog_score)
    # Freeze a second model at the first release for a 2024 target month.
    split = data.loc[data.month >= "2024-01", "releaseDate"].min()
    fixed = fit_override_table(data[data.releaseDate < split])
    for idx, row in data.iterrows():
        prior = data[data.releaseDate < row.releaseDate]
        data.loc[idx, "rolling"] = predict(row, fit_override_table(prior))
        if row.releaseDate >= split:
            data.loc[idx, "fixed"] = predict(row, fixed)
        data.loc[idx, "majority_override"] = "Miss" if row.votes >= 6 else row.frozen
    data.to_csv(RESULTS / "analog_lgbm_hybrid_replay.csv", index=False)
    print("Training table for fixed test:\n", fixed)
    for frame in (data, data[data.releaseDate >= split]):
        for name in ("frozen", "majority_override", "rolling", "fixed"):
            if frame[name].isna().any():
                continue
            right = frame[name] == frame.actual
            print(len(frame), name, int(right.sum()), right.groupby(frame.actual).sum().to_dict())
    print(data.loc[data["rolling"] != data.frozen, ["month","actual","votes"]].to_string(index=False))


if __name__ == "__main__":
    main()
