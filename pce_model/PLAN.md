# Historical PCE component bridge backtest

User authorization: choose inputs and implement the papers' architecture, then report measured historical accuracy.

Architecture: use official BEA PCE price and nominal expenditure data, mapped BLS CPI/PPI inputs, lagged spending shares, and the Flash PCE Fisher formula. Forecast unmatched categories from their own past data; compare to a statistical CPI bridge and lagged-PCE baselines. Granularity depends on the source mapping available. Do not claim an exact replication if mappings or seasonal adjustments differ.

Evaluation: chronological expanding/rolling fits only, no random splits. Target monthly seasonally adjusted headline and core PCE inflation. Freeze model settings before scoring 2019 onward; report MAE, RMSE, bias, within 0.05/0.10 percentage points, and subperiods. Latest revised series imply a pseudo-real-time backtest, not vintage-correct release prediction. Same-month CPI/PPI are allowed only for the post-CPI/PPI nowcast; no same-month PCE prices or expenditures are model inputs.

Plan:
1. Collect official BEA prices/spending and CPI/PPI source mapping; cache responses and metadata without credentials.
2. Implement and test Fisher aggregation, calendar-month growth and past-only training.
3. Run component bridges and benchmarks with identical evaluation months; save every prediction and component contribution.
4. Independently recompute reported metrics, inspect worst misses and limitations, and deliver reproducible code and results.

Isolation: research artifacts live only under pce_model; existing application code and databases stay read-only. No commits or deployment are needed for this analysis.
