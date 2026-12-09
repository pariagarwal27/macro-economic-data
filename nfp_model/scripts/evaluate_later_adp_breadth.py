"""Conditional replay of an ADP industry breadth correction for NFP Beat calls."""
import sqlite3
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler
from rebuild_nfp_direction import ROOT, origin_cutoff

FEATURES = ["breadth", "cyclical_k", "private_minus_consensus_k"]


def main():
    saved = pd.read_csv(ROOT / "results/residual_regime_correction.csv")
    with sqlite3.connect((ROOT / "data/databases/nfp_new.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        adp = pd.read_sql_query("select reference_month, release_date, sector, value from adp_industry_first_release", db)
    assert not adp.duplicated(["reference_month","sector"]).any()
    data = saved.sort_values(["releaseDate","month"]).reset_index(drop=True)
    for i, row in data.iterrows():
        cutoff = origin_cutoff(pd.Series({"release_date": row.releaseDate}))
        # Date-only archive: exclude the entire local cutoff day conservatively.
        before = cutoff.tz_convert("America/New_York").date().isoformat()
        part = adp[(adp.reference_month == row.month) & (adp.release_date < before)]
        if len(part) != 10 or part.value.isna().any():
            continue
        values = part.set_index("sector").value / 1000
        data.loc[i, FEATURES] = [(values > 0).mean(),
            values[["construction","manufacturing","trade_transportation_utilities","professional_business_services"]].sum(),
            values.sum() - row.current_consensus]
        data.loc[i, "adp_release"] = part.release_date.max()
    split = data.loc[data.month >= "2024-01", "releaseDate"].min()
    for name in ("expanding", "fixed"):
        data[name] = data.majority_call
    for idx, row in data[data.month >= "2024-01"].iterrows():
        if row.majority_call != "Beat" or row[FEATURES].isna().any():
            continue
        for name, before in (("expanding", row.releaseDate), ("fixed", split)):
            prior = data[(data.releaseDate < before) & (data.month < row.month)].dropna(subset=FEATURES)
            y = prior.actual == "Miss"
            if len(prior) < 12 or y.nunique() < 2:
                continue
            # Balanced weights estimate relative downside evidence, reducing
            # sensitivity to the unusually high Beat frequency of early months.
            model = make_pipeline(RobustScaler(), LogisticRegression(C=.25, class_weight="balanced"))
            model.fit(prior[FEATURES], y)
            score = model.predict_proba(data.loc[[idx],FEATURES])[0,1]
            data.loc[idx,name+"_score"] = score
            data.loc[idx,name+"_training_n"] = len(prior)
            if score >= .60:
                data.loc[idx,name] = "Miss"
    for name in ("majority_call","expanding","fixed"):
        ok = data[name] == data.actual
        later = data.month >= "2024-01"
        assert (data.loc[data.majority_call == "Miss",name] == "Miss").all()
        print(name, int(ok.sum()), int(ok[later].sum()), ok.groupby(data.actual).sum().to_dict())
        print(data.loc[data[name]!=data.majority_call,["month","actual",name]].to_string(index=False))
    print("Later coverage",data.loc[later, FEATURES].notna().all(axis=1).sum())
    data.to_csv(ROOT / "results/later_adp_breadth_correction.csv",index=False)


if __name__ == "__main__":
    main()
