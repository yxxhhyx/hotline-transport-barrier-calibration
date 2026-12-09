# Where each manuscript number comes from

All paths are relative to `output_dir` in your config. Unless noted, outputs are
**proportions** (0.584 = 58.4%) and contrasts are **proportion differences**
(0.162 = 16.2 percentage points); multiply by 100 to compare with the manuscript.
`out_of_domain_sensitivity/` and `figures/` already report percentages.

Common filter, called **PRIMARY** below:
`method == "ppi_pooled600" & scenario == "reference_observed" & model_surrogate == 0.5`
(identified mode, `calibration/`).

Period codes: `pre_962120_2016_2017` (2016-2017), `baseline_2018_2019`,
`pandemic_2020_2021`, `y2022_jan_feb`, `acute_stress_2022_03_06` (Mar-Jun 2022),
`recovery_2022_07_11` (Jul-Nov 2022), `pandemic_2020_01_2022_02` (Jan 2020-Feb 2022
combined), `all_core` (all periods). See [glossary.md](glossary.md).

## Main text

| Manuscript item | File | Rows and column |
|---|---|---|
| Overall F1 0.858, facility F1 0.741 (point estimates) | `calibration/period_performance.csv` | `cohort == "all"`, `period == "all_core"`, `convention == "gold_resolved_abstention_penalized"`; column `f1`. The manuscript's F1 intervals come from a separate evaluation step (see README). |
| Specificity 82.6% vs 49.1% (overall), 95.2% vs 80.0% (facility) | `calibration/period_performance.csv` | as above with `period` = baseline or acute; column `specificity` |
| Uncorrected overall-barrier proportions (57.0%, 54.8%, 54.2%, 83.3%, 51.8%) | `calibration/endpoint_counts.csv` | `endpoint == "continuity_disruption"`; column `completecase_prevalence` (known model outcomes only) |
| Facility share of barrier reports (12.0%, 26.8%, 31.4%, 50.0%, 36.8%) | `figures/figure3A_data.csv` | `group == "fac"`; column `pct` |
| Uncorrected spring increase 26.3 (23.6 to 29.0), facility 34.8 (32.5 to 37.2) | `calibration/model_completecase_contrasts.csv` | `contrast == "acute_vs_baseline"`; `estimate`, `ci_low`, `ci_high` (complete case, Wald) |
| Corrected spring increase 16.2 (7.6 to 24.2), facility 30.1 (22.1 to 37.4), and the other corrected contrasts | `calibration/contrasts.csv` | PRIMARY, column `contrast`; `estimate`, `ci_low`, `ci_high` |
| In-domain differences (9.6, 29.5, 11.8; -4.3, 15.8, -12.2) | `out_of_domain_sensitivity/calibrated_contrasts_full_vs_in_domain.csv` | `analysis == "in_domain"`; `estimate_pp`, `ci_low_pp`, `ci_high_pp` |
| Tipping points (12.1, 35.4, 7.3, 5.3, 2.9) | `out_of_domain_sensitivity/out_of_domain_tipping_point.csv` | column `tipping_delta_pp_opposite_deltas_in_a_and_b` |
| Observed mean errors (-18.0 to -4.0 overall; -9.3 to 0.0 facility) | `calibration/corrected_prevalence.csv` | per period: PRIMARY `estimate` minus the `model_auxiliary_mean` `estimate` (q = 0.5) for the same period and endpoint |
| 5,856 in-domain / 2,498 out-of-domain reports | `out_of_domain_sensitivity/metadata.json` | `n_in_domain`, `n_out_domain` |
| Recall 96.6% (94.7% to 98.5%) | `recall_audit/recall_audit_summary.json` | `first_pass_core_recall`, `first_pass_core_recall_95ci` |

## Figure 3

| Panel | File | Notes |
|---|---|---|
| A | `figures/figure3A_data.csv` | Wilson intervals; barrier-positive reports only |
| B, C | `figures/figure3BC_data.csv` | `model` = uncorrected model mean over all reports with unknown = 0.5 (`model_auxiliary_mean`), so it can differ slightly from the complete-case value in the text (for example 26.2 vs 26.3); `cal`, `lo`, `hi` = PRIMARY |

## Multimedia Appendix 1

| Table | File | Rows and columns |
|---|---|---|
| S4, "Full cohort/reference n" | `calibration/corrected_prevalence.csv` | PRIMARY; `full_n`, `reference_n` |
| S4, "PPI q=0.5" | same | PRIMARY; `estimate`, `ci_low`, `ci_high` |
| S4, "PPI q=0; q=1" | same | `method == "ppi_pooled600"`, `model_surrogate` 0 or 1; `estimate` |
| S4, "RG score" | same | `method == "rogan_gladen_pooled600"`, `model_surrogate == 0.5`; `estimate`, `ci_low`, `ci_high` |
| S5, raw events/denominator | `calibration/endpoint_counts.csv` | `positive` / `resolved_n` |
| S5, raw difference | `calibration/model_completecase_contrasts.csv` | `estimate`, `ci_low`, `ci_high` |
| S5, raw relative risk | `calibration/model_completecase_contrasts.csv` | `rr`, `rr_ci_low`, `rr_ci_high` (log-scale Wald) |
| S5, PPI difference | `calibration/contrasts.csv` | PRIMARY |
| S7 | `out_of_domain_sensitivity/out_of_domain_by_period_and_reason.csv` | the manuscript row "Pilot, case example, duplicate, or other" (25 reports) is the sum of the reasons duplicate/other (4), duplicate text (6), pilot or case example (13) and legacy scope exclusion (2); select these reasons by name, not by row position |
| S8 | `recall_audit/recall_audit_stratum_estimates.csv`, `recall_audit/recall_audit_summary.json` | `population_n`, `sample_n`, `sampling_weight`, `observed_*_n`; summary for the totals |
| S9 | `out_of_domain_sensitivity/calibrated_contrasts_full_vs_in_domain.csv` | `analysis` = `full_cohort` / `in_domain`; endpoint names as in the table |
| S10 | `out_of_domain_sensitivity/out_of_domain_tipping_point.csv` | later period only = `..._delta_in_period_a_only`; earlier only = `..._delta_in_period_b_only`; opposite = `..._opposite_deltas_in_a_and_b` |
| Figure S3A | `calibration/` | identified (primary) mode |
| Figure S3B | `calibration_latent_sensitivity/` | run with `--endpoint-mode latent`; reference-bounds points are midpoints of the bounds after period proportions are constrained to 0 to 1 |

## Not produced by this repository

- Table S1 (full classification performance, macro-F1, categorical fields, joint
  endpoints) and the F1 intervals; repeated-annotation agreement.
- Table S2 (barrier profiles by need group), Table S3 and Figure S4 (monthly patterns
  and segmented Poisson models), Table S6 and Figure S2 (pathway decomposition and
  need-group adjustment).
- Figures 1, 2, and S1; Table S11.
- Do not fill Table S1 from `period_performance.csv`: its F1 intervals differ from the evaluation step.
- The retrieval, screening and LLM annotation pipeline (the prompt and schema are in
  `prompt/`).
