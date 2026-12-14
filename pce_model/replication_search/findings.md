# Flash PCE replication search findings

The requested complete strict-paper replication remains incomplete. No verified author replication package was found in the searched publication/appendix, Chicago Fed author/team listings, author research page, GitHub repository/code searches, or indexed research-archive searches. This is a search finding, not proof that no private/unindexed code exists.

## New concrete evidence

Found independent repository mrmikerbrown-maker/flash-pce, pinned to f577a143952e3ac55043d94761e0025d61e517e0. Its Google Apps Script is archived locally for inspection, not executed. It is not identified as author-provided code. Its own implementation chooses among3/6/12/24-month averages and SA/NSA variants using36-month MAE; adds a five-year same-month residual correction; averages some source indexes equally; uses nearest proxies; and excludes selected pandemic/shutdown months in selection scoring. These are independent implementation choices, not recovered author specifications. It cannot certify resolution of the45 gaps.

Verified with BLS API catalog: PCU622---622--- is all Hospitals (238 monthly observations); PCU621511621511 is Medical laboratories; PCU621512621512 is Diagnostic imaging centers; PCU5221105221103 is Commercial banking-Trust services. The all-hospitals source resolves a prior proxy issue but not BEA seasonal adjustment. Trust-services source classification is resolved; the prior univariate flag was a mapping omission. The two laboratory source identities do not establish their BEA composite weights.

BEA Chapter4 describes concurrent X-13 adjustment with annually reviewed specifications and factors. It does not provide the missing per-series models/outliers/interventions in the passages found. Chapter5 identifies input-cost families and component sources, including trust services, but does not supply the Flash authors exact univariate forecasting estimators. BEA-only price-construction methods and the authors nowcasting choices are different specifications.

The updated ledger accounts for all45 entries: one source-level resolution, three partial source resolutions,41 unresolved. A source-level resolution does not establish an entire historical replication. No category has been silently dropped, filled with a new regression, or assigned invented composite weights.

## Requested backtest comparison

Current model exact one-decimal accuracy independently rechecked: core51/92(55.43%); headline52/92(56.52%). A complete strict-paper model has no valid score yet. Reporting a score would require unsupported choices for the remaining categories; a partial basket renormalized to100% would measure a different target. Prior ad-hoc approximations and exact-hit calibration results are not relabeled paper replication.

## Search trail and sources

- https://www.chicagofed.org/publications/chicago-fed-letter/2026/529
- https://www.chicagofed.org/-/media/publications/chicago-fed-letter/2026/cfl529-appendix.pdf
- https://www.chicagofed.org/people/h/hobijn-bart
- https://www.chicagofed.org/people/p/pennington-will
- https://www.barthobijn.net/ResearchHobijn.html (retrieved directly; no linked Flash replication package found)
- https://www.bea.gov/resources/methodologies/nipa-handbook/pdf/chapter-04.pdf
- https://www.bea.gov/resources/methodologies/nipa-handbook/pdf/chapter-05.pdf
- https://www.bea.gov/help/faq/521
- https://www.bls.gov/cpi/additional-resources/pce-cpi-code-mapping.htm
- https://github.com/mrmikerbrown-maker/flash-pce/tree/f577a143952e3ac55043d94761e0025d61e517e0

GitHub queries included Flash PCE, PCE nowcast Hobijn, Hobijn PCE, Barlevy inflation, cfl529, Flash_PCE_Nowcast. Web queries included exact title/DOI plus replication/code/univariate, author names, indexed Zenodo/OSF/Dataverse entries, BEA PCE seasonal specification files/.spc and composite weights. Search results alone were not treated as authoritative specifications.

## Exact missing information to request from the authors

1. Per-category univariate model family/order, estimation window and parameter-selection procedure.
2. X-13 specification files or complete series-level transformation/ARIMA/outlier/intervention settings, including pandemic treatment and concurrent-vintage procedure.
3. Historical leaf/group concordance and detailed composite-source weights, including unpublished food and financial/insurance/service categories.
4. Missing-BLS sibling grouping/weight conventions and historical source-change dates.
5. Raw/vintage input definitions and reference backtest predictions for verification.

This list is a prepared technical request only; no message has been sent to the authors.
