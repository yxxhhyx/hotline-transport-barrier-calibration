# Period-specific error correction for LLM-coded medical transport barriers

Analysis code for the manuscript *Cross-Organizational Medical Transport Barriers in
Patient Feedback: Cross-Sectional Study With Large Language Model Classification and
Error Correction* (JMIR, manuscript 114553, under revision). A large language model
(DeepSeek-V4-Flash) coded Shanghai 12320 Health Hotline reports for medical transport
barriers and their location. Because classification error changed over time, period
comparisons were corrected with a 600-report human reference.

No data are included. See [data/README.md](data/README.md) for the input formats.

**For reviewers:** [docs/manuscript_map.md](docs/manuscript_map.md) lists, for each
manuscript number produced by this repository, the output file and the rows and column
it comes from (items produced outside this repository are listed at the bottom of that
file).
[docs/glossary.md](docs/glossary.md) maps code names to manuscript terms.
`scripts/minimal_estimator.py` is a short standalone version of the primary
estimator; a unit test checks that it gives exactly the same results as
`calibration.py`.

## Contents

| Path | Purpose | Manuscript |
|---|---|---|
| `scripts/calibration.py` | Period-specific residual calibration, paired bootstrap, performance, Rogan-Gladen comparator, q = 0/1 sensitivities | Figure 3B-C, Tables S4, S5; period-specific specificity |
| `scripts/calibration.py --endpoint-mode latent` | Sensitivity treating unclear barrier location as potential facility involvement | Figure S3 |
| `scripts/out_of_domain_sensitivity.py` | Reports outside the reference sampling domain: counts, in-domain rerun, tipping point, barriers without an identified facility location | Tables S7, S9, S10 |
| `scripts/recall_audit.py` | Stratified recall audit of first-pass screening exclusions | Table S8 |
| `scripts/figure3.py` | Figure 3 | Figure 3 |
| `scripts/minimal_estimator.py` | The primary estimator and its bootstrap only, about 50 lines of code | Figure 3B-C, Table S5 (PPI column) |
| `scripts/common.py` | Analysis periods, Wilson intervals, configuration | — |
| `prompt/prompt_v3_6_zh.md`, `prompt/schema_v3_6.json` | Original Chinese system prompt and JSON output schema used for annotation, byte-identical to the run files (see `prompt/SHA256SUMS`) | Multimedia Appendix 4 |
| `prompt/prompt_v3_6_en.md` | English translation of the prompt (the Chinese original is authoritative) | Multimedia Appendix 4 |
| `tests/test_units.py` | Hand-checkable unit tests and edge cases | — |
| `tests/make_synthetic_data.py`, `tests/run_synthetic.sh` | Synthetic data generator and an end-to-end smoke test | — |
| `docs/` | Manuscript-to-output map and glossary | — |

Annotation settings: DeepSeek API model identifier `deepseek-flash`, temperature 0,
thinking disabled, JSON-object output, maximum 2,048 output tokens. Each request
contained the system prompt and one report narrative only.

## Method

Two binary endpoints are coded per report. Overall barrier: `continuity_disruption = yes`
(1) vs `no_explicit_disruption` (0); `unknown` is missing. Facility barrier: a barrier
located at a sending or receiving facility (1); any other known report is 0, including
barriers with unclear location.

For each of 6 periods (2016-2017, starting 1 June 2016 with the study window;
2018-2019, the baseline; 2020-2021; Jan-Feb 2022; Mar-Jun 2022; Jul-Nov 2022; the
window ends 30 November 2022 and reports outside it stop the scripts):

```
corrected_p = mean over all cohort reports in p of model score
            + mean over reference reports in p of (human label - model score)
```

- The reference mean gives equal weight to every reference report in the period,
  pooling both reference cohorts (`method = ppi_pooled600`, the primary analysis).
- Unknown model outcomes receive score q = 0.5 in both terms; q = 0 and 1 are
  sensitivity analyses. Labels are never changed.
- Combined periods are weighted by cohort report counts.
- Intervals: 3,000 paired bootstrap resamples (seed 2026100406) of reference reports
  within reference-cohort x period cells, preserving cell sizes. Cohort scores are
  held fixed. Every contrast is computed within each resample, and 95% intervals are
  the 2.5th and 97.5th percentiles. In the primary (identified) analysis, estimates
  and intervals are not truncated to [0, 1].
- Intervals are conditional on the reference labels: they reflect sampling of the
  reference reports, not adjudication error, prompt development, or dependence
  between reports.
- Assumption: the mean error in each period's reference reports applies to all
  cohort reports in that period, including those outside the reference sampling domain.

The `contrasts.csv` and `corrected_prevalence.csv` outputs also contain
`ppi_legacy378`, `ppi_new222` and `ppi_covered_domain600`. These use each reference
cohort separately, or weight the cohorts by the sampling frames they represent.
They show how much the results depend on reference provenance and are not the
primary analysis. In `ppi_covered_domain600` the legacy reference reports are treated
as a census of themselves, so their residual is held fixed and only the new-cohort
residual is bootstrapped.

Outputs not reported in the manuscript include these three variants, the
`2020_2021_vs_baseline` contrast, the `period_performance.csv` intervals, and the
`estimate_constrained` / `ci_*_constrained` columns. The Rogan-Gladen comparator drops
bootstrap replicates with a nonpositive denominator; `bootstrap_finite_fraction`
gives the share kept. In `--endpoint-mode latent` (Figure S3) the `estimate` and
`ci_*` columns are constrained to [0, 1], because the reference scenarios there are
bounds; `estimate_unconstrained` keeps the raw value.

Units: `calibration/` reports proportions and proportion differences (0.162 = 16.2
percentage points). `out_of_domain_sensitivity/` and `figures/` report percentages.

Primary rows: `method == "ppi_pooled600"`, `scenario == "reference_observed"`,
`model_surrogate == 0.5` in `outputs/calibration/`.

## Running

Python 3.11 or later when installing the pinned versions in `requirements.txt` (NumPy
2.3.4 requires Python >= 3.11); older compatible NumPy versions also run on Python 3.10.
The published results were produced with Python 3.12. `requirements.txt` pins numpy,
pandas and matplotlib versions; other recent versions should give the same numbers.

```bash
pip install -r requirements.txt
cp config.example.json config.json      # then edit paths; config.json is git-ignored
cd scripts
python3 calibration.py --config ../config.json
python3 calibration.py --config ../config.json --endpoint-mode latent
python3 out_of_domain_sensitivity.py --config ../config.json
python3 recall_audit.py --config ../config.json
python3 figure3.py --config ../config.json
```

The first block runs from `scripts/`; the test block below runs from the repository root.

Tests with synthetic data (no real data needed), from the repository root:

```bash
python3 tests/test_units.py      # hand-checkable unit tests and edge cases
bash tests/run_synthetic.sh      # runs every script end to end on a synthetic cohort
python3 scripts/calibration.py --config tests/config_synthetic.json   # full 3,000-resample run
```

Input checks: every script stops with an error on duplicate ticket IDs, blank or
misspelled labels, a locus without a barrier (or the reverse), unknown status in the
human reference, a missing reference cohort, blank event dates, or an undefined
exposure-ledger status.

Bootstrap reproducibility: resamples are drawn by row position within each reference
cohort and period, so exact reproduction of the published intervals needs the reference
files in the same row order as the study files. Sorting or filtering them changes the
intervals slightly, though not the point estimates. Check the SHA-256 hashes of the
input files before comparing intervals.

With the study data, these scripts reproduce Tables S4, S5 and S7-S10 and the Figure 3 data
exactly (differences below 1e-13, floating point only). The F1 intervals reported in the
manuscript come from the separate model-evaluation step (2,000 within-period resamples,
seed 20261004), which is not part of this repository; `period_performance.csv` gives
close but not identical intervals. Analyses outside this repository are listed at the
end of [docs/manuscript_map.md](docs/manuscript_map.md).

## Contributors

OpenAI Codex assisted with reviewing the calibration code, identifying a repeated count in the Rogan–Gladen fit summary, and verifying the synthetic test suite.

## License and citation

Code: MIT License (see `LICENSE`). The prompt and schema are provided for reproducibility of the study. Citation: to be added after publication.
