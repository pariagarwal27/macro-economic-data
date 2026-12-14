# Detailed Flash PCE comparison

Preserve the original results and raw BEA vintage. New artifacts live in `pce_model/detailed_results`; do not tune on the previously reported 2019–2026 errors.

1. Parse BEA's source mapping workbook and its hierarchy. Use more granular, disjoint PCE categories, retaining opaque aggregate categories where subdivision would require signed or changing membership. Reconcile headline/core nominal spending every month.
2. Match CPI sources against official FRED series metadata by component name and seasonal status. Add PPI sources for healthcare, transportation, financial services, insurance, and other documented categories. Store every source match and unresolved source.
3. Use mapped observed monthly price changes directly, with past-only corrections for differences between published inputs and BEA detailed PCE prices/seasonality. Unmapped categories use univariate historical forecasts. Evaluate a detailed statistical bridge as a separately labeled comparator. Aggregate with lagged expenditure shares and the Flash PCE Fisher approximation.
4. Set settings before scoring. Use pre-2019 data for any calibration, then freeze. Reuse exactly the saved 92 test months and actual targets, with no target-month PCE price/spending inputs. Report all specified variants and paired comparisons, including failures to improve.
5. Test hierarchy reconciliation, future-value invariance, missing-month treatment, and independent metric recomputation. Record revised-data, historical mapping and seasonal-adjustment limitations.
