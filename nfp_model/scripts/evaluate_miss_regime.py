"""Conditional walk-forward NFP miss diagnostic. Fixed specifications, all months scored."""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from rebuild_nfp_direction import ROOT, prepare_history, training_rows

def design(frame):
    month = pd.to_datetime(frame.target_month).dt.month
    # Smooth seasonality plus month-specific effects shrunk towards the common rate.
    phase = 2 * np.pi * month / 12
    seasonal = np.column_stack([np.sin(phase), np.cos(phase),
                                np.eye(12)[month.to_numpy() - 1]])
    services = (frame.ism_services_employment_latest - 50).clip(-15, 15)
    return np.column_stack([seasonal, services.fillna(0) / 5, services.isna()])

def analog_score(train, origin):
    # Compare economic conditions relative to what forecasters already expect.
    columns = ["consensus_vs_trend", "adp_vs_consensus", "ism_services_employment_latest",
               "initial_claims_4week_change", "continuing_claims_4week_change"]
    values = train[columns]
    spread = (values.quantile(.75) - values.quantile(.25)).replace(0, np.nan)
    distance = ((values - origin.iloc[0][columns].astype(float)) / spread).abs().clip(upper=4)
    # Missing comparisons receive a one-IQR distance, including sparse early months.
    nearest = distance.fillna(1).mean(axis=1).nsmallest(max(5, round(len(train)**.5))).index
    return (train.loc[nearest,"target_actual"] <= train.loc[nearest,"current_consensus"]).mean()


def main():
    history, *_ = prepare_history(ROOT / "data/databases/nfp_new.sqlite3")
    benchmark = pd.read_csv(ROOT / "results/unified_main_nfp/last58.csv")
    # Choose the analog threshold solely on releases preceding the matched evaluation.
    calibration = []
    first = history.loc[history.target_month == benchmark.month.min()].iloc[0]
    for _, earlier in history[history.release_date < str(first.release_date)].iterrows():
        if pd.isna(earlier.target_actual) or pd.isna(earlier.current_consensus):
            continue
        train = training_rows(history, earlier)
        if len(train) >= 60:
            calibration.append((analog_score(train, earlier.to_frame().T),
                                earlier.target_actual <= earlier.current_consensus))
    probabilities, labels = np.array(calibration).T
    def utility(cut):
        calls = probabilities >= cut
        recall = calls[labels == 1].mean()
        return (recall >= .30, (calls == labels).mean(), recall)
    threshold = max((.35, .40, .45, .50, .55, .60, .65), key=utility)
    print("Analog calibration:", len(labels), "months, threshold", threshold)
    records = []
    for row in benchmark.itertuples():
        origin = history.loc[history.target_month == row.month]
        train = training_rows(history, origin.iloc[0])
        assert origin.iloc[0].target_actual == row.actual and origin.iloc[0].current_consensus == row.consensus
        y = (train.target_actual <= train.current_consensus).astype(int)
        # Recent observations carry more weight as the historical miss rate changes.
        ages = pd.Period(row.month, freq="M").ordinal - pd.PeriodIndex(train.target_month, freq="M").asi8
        weights = np.exp2(-ages / 36)
        model = LogisticRegression(C=1, solver="lbfgs")
        model.fit(design(train), y, sample_weight=weights)
        probability = model.predict_proba(design(origin))[0, 1]
        # Also test a conservative correction: retain existing Miss calls.
        call = "Miss" if probability >= .5 else "Beat"
        analog = analog_score(train, origin)
        records.append(dict(analog_score=analog, analog="Miss" if analog >= threshold else "Beat", month=row.month, actual=row.actualDirection, frozen=row.forecast,
                            frozen_beat_score=row.score, miss_score=probability, challenger=call,
                            combined="Miss" if "Miss" in (call,row.forecast) else "Beat",
                            latest_training_release=train.release_date.max()))
    result = pd.DataFrame(records)
    result.to_csv(ROOT / "results/miss_regime_replay.csv", index=False)
    for sample in (result, result[result.month >= "2024-01"]):
        for name in ("frozen","challenger","combined","analog"):
            ok = sample[name] == sample.actual
            print(len(sample),name,int(ok.sum()),ok.groupby(sample.actual).sum().to_dict())

if __name__ == "__main__":
    main()
