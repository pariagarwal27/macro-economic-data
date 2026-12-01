# NFP input repair and chronological rebuild

## Intent and selected approach

The user selected repairing inputs and rebuilding with chronological validation.
The aim is to improve both Beat and Miss identification relative to same-month
consensus. The aspirational 80–90% accuracy target is evaluated, not assumed.

Approaches considered:

1. **Selected:** repair input evidence and train/live consistency, then evaluate
   compact models with chronological selection. This addresses data defects and
   makes improvements measurable; it may reveal insufficient predictive signal.
2. Keep the existing 56-input architecture and fill its live inputs. This could
   unblock live inference but would retain the demonstrated historical weakness.

## Scope and deliverables

Build a versioned input contract, validated historical reconstruction, compact
chronological research runner, frozen candidate export with Python/TypeScript
parity probes, and dashboard readiness diagnostics. Add meaningful regression
tests for timing, units, missingness, delayed releases, and selection leakage.
Update the outdated model documentation. Preserve existing user modifications.

Do not promise any level of future accuracy. Do not manufacture data, relabel
small surprises, omit difficult months, or optimize using future outcomes.
Do not enable production based on reused historical results alone.

## Target, origins and cutoffs

Beat means first-release total NFP strictly above a frozen same-month consensus;
Miss includes equality. Report ties separately so their treatment is visible.
Use target month and authoritative scheduled/actual release timestamp as explicit
origin fields. Never infer the target solely by subtracting a month from the
release date: delayed and simultaneous releases must remain separate origins.

Default final forecast cutoff is 20:00 America/New_York on the calendar day
before release. Earlier shadow snapshots use min(as-of time, final cutoff).
Timezone-aware timestamps and daylight-saving transitions are mandatory.
No call may be newly generated after the outcome release. Stored historical
snapshots can still be displayed as historical records.

Preserve the schedule version known at generation time, including its announced
and captured timestamps. A reschedule creates a new origin/snapshot version;
it never rewrites an earlier forecast. Replay may use an eventual actual release
date only with an explicit conditional-schedule label when contemporaneous
schedule evidence is absent. Such a replay cannot establish prospective validity.

## Evidence contract

Each raw observation records source ID/URL, metric, units, reference period,
publication time, actual capture time, vintage identifier, value and verification
status. Validate finite numeric values, target/reference period compatibility,
units and timestamps before feature assembly. Store reason codes for rejection.

Verified prospective inputs require publication and capture by cutoff plus
verified extraction and units. A historical provider match proves neither
capture before cutoff nor an original vintage. Such observations are allowed
only in explicitly conditional research and cannot certify live readiness.
Missing timestamps, naive timestamps and unknown units fail verification.
Never backdate today's captures. Missing data is not zero.

Verification is source-specific and explicit: retain raw bytes/hash and require
a tested extractor with schema, series identity, reference period, units and
publication-time checks. Record the verifier/version and check results. Existing
collectors are unverified until they meet those checks. For manually supplied
evidence, require a separate attestation record identifying operator, time and
the extraction/unit/publication checks performed. Neither capture alone nor an
imported boolean establishes verification. If no eligible verified source exists,
readiness remains false with actionable reasons; conditional replay still works.

Consensus must be an archived snapshot explicitly tied to target month, with
capture time and source. Revisions after cutoff cannot overwrite the snapshot.
Claims normalize headcounts to thousands exactly once. JOLTS rates and levels
are distinct metrics; no unverified level reconstruction from payroll levels.
Raw dates without times cannot certify same-day availability.

## Initial compact inputs

Builder defaults, subject to documented coverage diagnostics:

- Consensus; latest three published NFP first prints and prior surprises.
- Current ADP change/surprise when published, with explicit reference month.
- Initial/continuing claims four-week averages and changes, reference-week
  coverage and observation age. Never use later weeks at earlier cutoffs.
- Latest available JOLTS openings/hires changes, with lag and vintage recorded.
- ISM manufacturing/services employment, with reference month and age.
- Prior CES aggregate weekly hours change where definition and vintage match.
- Consensus relative to trailing payroll trend and ADP relative to consensus.

Exclude unimplemented forecast dispersion, sector payroll and services subindex
features from the initial compact candidate. Do not silently fabricate them.
Do not assume that lagged ISM values describe the target month.

Historical repairs propagate to dependent changes, surprises and rolling means;
masking a raw value must also invalidate derived features that depend on it.
The same versioned formulas and unit fixtures govern Python and TypeScript.

Strikes, weather and government disruptions are a later separately registered
candidate only if pre-cutoff evidence and enough history exist. Align exposures
to the pay period including the 12th; post-release narratives are explanations
for investigation, never predictors. Do not add an event override from a known
failed month.

## Missingness and readiness

Consensus, explicit target/release mapping and valid evidence provenance are
mandatory for verified shadow forecasts. Optional compact numeric predictors
may be missing; fit imputers on training data only and include missingness/age
features. Record exact coverage, stale values and exclusions per forecast.

Default builder policy: require at least 80% compact predictor coverage for a
verified shadow call; otherwise show awaiting-inputs with reason codes. This is
a readiness rule, not a way to inflate evaluated accuracy. Historical research
scores every eligible origin and separately reports coverage failures; historical
research predictions with imputation are labeled conditional.

## Chronological selection and comparison

Freeze a small candidate registry before running the rebuilt comparison:
regularized logistic regression, shallow LightGBM, and a compact Ridge surprise
model converted to a directional probability using earlier residuals only.
Compare balanced/unweighted loss and a fixed 24-month recency variant. Keep
the registry modest and log all attempted settings and input hashes.

Use the last 120 eligible published outcomes, minimum 60. An outcome must be
published strictly before the origin cutoff, including during same-day releases.
At each outer origin select candidate settings/threshold using prior-origin
out-of-fold forecasts only (last 48 available, minimum 24), whose outcomes were
already published by that cutoff. Default to a fixed preregistered configuration
until sufficient validation exists. Imputation, scaling, feature filtering,
probability calibration and threshold selection must all exclude the outer label.

Selection first requires validation accuracy at least the prior-only majority
baseline, then ranks eligible candidates by balanced accuracy, Brier score,
and simplicity. If none qualify, explicitly report no qualifying candidate;
continue reporting the registered fixed benchmark without a promotion claim.
The majority class is determined from prior training labels, never outer labels.

Report accuracy, balanced accuracy, each class recall/precision, confusion matrix,
Brier score, yearly results, paired block-bootstrap uncertainty and coverage.
Compare the frozen model on its 58 saved months, and separately report broader
conditional replay performance. It is not a controlled ablation of the old
training process unless that process can first be reproduced.

The existing 2022–2026 history is repeatedly inspected. Chronological rebuilding
reduces leakage but does not make it an untouched holdout. Evidence of future
performance requires immutable forecasts frozen before new releases.

## Candidate export and rollout

Export a candidate artifact with configuration, threshold, feature contract,
training cutoff, source hashes, dependency versions and parity probes. Enable
shadow integration only after formula/probability parity and input tests pass.
Keep the current registered model unless the rebuilt candidate demonstrates
both higher overall accuracy and higher Miss recall on matched diagnostics,
with Beat recall at least 75%; report uncertainty and repeated-selection limits.
These are engineering screening criteria chosen by the builder, not proof of
future superiority. Production remains disabled pending prospective evidence.

If no candidate clears the screen, deliver the repaired input pipeline and
shadow research tooling with an explicit no-improvement result. Do not replace
the model just because a new artifact was generated.

## Verification and completion

Test cutoff equality, late capture, future publication, timezone ambiguity,
unit conversions, missing-dependent features, wrong target/reference month,
delayed simultaneous releases and exclusion of unpublished training outcomes.
Verify that perturbing future rows leaves all earlier predictions and selections
unchanged. Compare Python and TypeScript feature/probability fixtures. Run the
affected NFP test suites and a complete reproducible research replay.

Deliver code, tests, per-month failure comparisons, input coverage/timing audit,
candidate registry and results. Clearly distinguish repaired code, historical
performance changes and unknown prospective performance. No implementation has
started before approval of this document.

## Builder discretion

The builder chooses module/file layout, small regularization grids, storage
adapter details and test fixtures. Existing SQLite/provider data may not meet
the verified contract: use explicit conditional research status and report gaps
instead of claiming a complete historical point-in-time reconstruction.
