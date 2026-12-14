# Published-method audit

Sources reread: Chicago Fed Letter529 (Flash PCE), its two-page technical appendix, Economic Perspectives2023No3 (Microforecasting Inflation), Cleveland Fed WP24-06 (Nowcasting Inflation).

Flash PCE uses previous-month nominal expenditure shares in appendix equation3. These are time-varying BEA shares, not a fixed numerical weight vector published in the paper. lagged_expenditure_weights.csv exports this rule on the existing214-category partition; it does not establish that the partition equals the authors' undisclosed implementation.

The article specifies direct BLS price inputs with applicable BEA seasonal adjustments, univariate forecasting for BEA-only components, and expenditure-weighted available siblings within the same BEA aggregate for missing BLS values. The exact univariate estimator, all composite-source weights, historical source concordance and series-specific seasonal-adjustment settings are not supplied in the article or two-page appendix.

The prior ridge penalty1,120-month regressions, month/source residual corrections, optimized offsets, kernel output bins and adaptive expert bonuses were implementation choices, not Flash PCE formulas. They are excluded from published_rules.py. Previous accuracy results describe those approximations and must not be relabeled Flash PCE replication accuracy.

Microforecasting Inflation separately specifies12-month OLS component/panel models and inverse prior12-month forecast squared-error weights. It uses172 selected components after exclusions. Its inverse-error forecast weights are distinct from consumption expenditure shares. Substituting that estimator into Flash PCE would create a cross-paper hybrid, not replicate either paper; no such substitution has been silently made.

The formula engine rejects missing component inflation rather than discarding unknown prices or renormalizing a partial basket. Full strict-replication backtest: not produced. replication_gaps.csv identifies categories requiring missing specifications or source corrections. Formula tests verify the published aggregation and same-parent missing-price rule. Earlier experimental results remain preserved.

References:
- https://www.chicagofed.org/publications/chicago-fed-letter/2026/529
- https://www.chicagofed.org/-/media/publications/chicago-fed-letter/2026/cfl529-appendix.pdf
- https://www.chicagofed.org/publications/economic-perspectives/2023/3
- https://www.clevelandfed.org/publications/working-paper/wp-2406-nowcasting-inflation
