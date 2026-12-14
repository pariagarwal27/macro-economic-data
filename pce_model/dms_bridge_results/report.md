# Cleveland Fed DMS CPI bridge comparison

## Results

Backtest months are matched exactly to the existing component-selected benchmark (2019 onward; 92 months per target). Exact accuracy means the forecast and BEA actual round to the same one-decimal monthly percent change using round-half-up.

| target   | model               |   correct |   n |   exact_accuracy_pct |   mae_pp |
|:---------|:--------------------|----------:|----:|---------------------:|---------:|
| core     | component_selected  |        57 |  92 |              61.9565 |   0.0427 |
| core     | current_model       |        51 |  92 |              55.4348 |   0.0474 |
| core     | dms_cpi_bridge      |        34 |  92 |              36.9565 |   0.0675 |
| core     | source_cleanup_only |        55 |  92 |              59.7826 |   0.0441 |
| headline | component_selected  |        53 |  92 |              57.6087 |   0.0402 |
| headline | current_model       |        52 |  92 |              56.5217 |   0.0455 |
| headline | dms_cpi_bridge      |        37 |  92 |              40.2174 |   0.0707 |
| headline | source_cleanup_only |        52 |  92 |              56.5217 |   0.0411 |

### Matched exact-accuracy comparison

| target   | benchmark           | candidate      |   candidate_correct |   benchmark_correct |   rescued |   spoiled |   n |
|:---------|:--------------------|:---------------|--------------------:|--------------------:|----------:|----------:|----:|
| headline | component_selected  | dms_cpi_bridge |                  37 |                  53 |        15 |        31 |  92 |
| headline | source_cleanup_only | dms_cpi_bridge |                  37 |                  52 |        13 |        28 |  92 |
| headline | current_model       | dms_cpi_bridge |                  37 |                  52 |        13 |        28 |  92 |
| core     | component_selected  | dms_cpi_bridge |                  34 |                  57 |        11 |        34 |  92 |
| core     | source_cleanup_only | dms_cpi_bridge |                  34 |                  55 |        12 |        33 |  92 |
| core     | current_model       | dms_cpi_bridge |                  34 |                  51 |        10 |        27 |  92 |

### Both headline and core correct

| model               |   both_correct |   n |
|:--------------------|---------------:|----:|
| current_model       |             37 |  92 |
| source_cleanup_only |             37 |  92 |
| component_selected  |             40 |  92 |
| dms_cpi_bridge      |             23 |  92 |

## Implemented method

For each target, the CPI-available state maps current-month seasonally adjusted CPI monthly inflation to the same-month BEA PCE monthly inflation using ordinary least squares with an intercept and the preceding 24 calendar months. The regression is refit each month and excludes the target-month PCE outcome. If current CPI or the full paired training window is unavailable, the fallback is the arithmetic mean of the preceding 12 PCE monthly inflation observations. Model inputs are headline CPI/CPIAUCSL for headline PCE and core CPI/CPILFESL for core PCE.

This is the documented CPI-to-PCE bridge state in the Cleveland Fed Dynamic Model Selection nowcast. It is a focused benchmark, not the complete DMS model: the headline DMS specification also has food, gasoline, and information-availability states. The paper's 24-month bridge window and 12-month moving-average fallback were kept fixed; no test-period tuning was applied.

## Interpretation and limits

The CPI bridge is evaluated against the same latest-revised BEA targets and dates as the project benchmark. CPI is assumed available for the target month, as in the existing timing proxy. The data files do not contain original release vintages, so these results are not a real-time release-accuracy estimate. This benchmark does not replace category-level CPI/PPI forecasting or BEA expenditure-share Fisher aggregation.

Sources: Cleveland Fed, [Working Paper 24-06, Nowcasting Inflation](https://www.clevelandfed.org/publications/working-paper/wp-2406-nowcasting-inflation); [technical FAQ](https://www.clevelandfed.org/-/media/project/clevelandfedtenant/clevelandfedsite/indicators-and-data/inflation-nowcasting/nowcasting_faqs.pdf).

Fallback counts:

| target   | method                       |   n |
|:---------|:-----------------------------|----:|
| core     | rolling24_cpi_pce_ols        |  81 |
| core     | trailing12_pce_mean_fallback |  11 |
| headline | rolling24_cpi_pce_ols        |  81 |
| headline | trailing12_pce_mean_fallback |  11 |
