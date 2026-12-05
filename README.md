# Period-specific error correction for LLM-coded medical transport barriers

Analysis code for the manuscript *[title to be added]* (JMIR, manuscript 114553,
under revision). A large language model (DeepSeek-V4-Flash) coded Shanghai 12320
Health Hotline reports for medical transport barriers and their location. Because
classification error changed over time, period comparisons were corrected with a
600-report human reference.

No data are included. See [data/README.md](data/README.md) for the input formats.

## Contents

| Path | Purpose | Manuscript |
|---|---|---|
| `scripts/calibration.py` | Period-specific residual calibration, paired bootstrap, performance, Rogan-Gladen comparator, q = 0/1 sensitivities | Figure 3B-C, Tables S4, S5; period-specific specificity |
| `scripts/calibration.py --endpoint-mode latent` | Sensitivity treating unclear barrier location as potential facility involvement | Figure S3 |
| `scripts/out_of_domain_sensitivity.py` | Reports outside the reference sampling domain: counts, in-domain rerun, tipping point, barriers without an identified facility location | Tables S7, S9, S10 |
| `scripts/recall_audit.py` | Stratified recall audit of first-pass screening exclusions | Table S8 |
| `scripts/figure3.py` | Figure 3 | Figure 3 |
| `scripts/common.py` | Analysis periods, Wilson intervals, configuration | — |
| `prompt/prompt_v3_6_zh.md`, `prompt/schema_v3_6.json` | Original Chinese system prompt and JSON output schema used for annotation, byte-identical to the run files (see `prompt/SHA256SUMS`) | Multimedia Appendix 4 |
| `prompt/prompt_v3_6_en.md` | English translation of the prompt (the Chinese original is authoritative) | Multimedia Appendix 4 |
| `tests/` | Synthetic data generator and an end-to-end smoke test | — |

Annotation settings: DeepSeek API model identifier `deepseek-flash`, temperature 0,
thinking disabled, JSON-object output, maximum 2,048 output tokens. Each request
contained the system prompt and one report narrative only.

## Method

Two binary endpoints are coded per report. Overall barrier: `continuity_disruption = yes`
(1) vs `no_explicit_disruption` (0); `unknown` is missing. Facility barrier: a barrier
located at a sending or receiving facility (1); any other known report is 0, including
barriers with unclear location.

For each of 6 periods (2016-2017; 2018-2019, the baseline; 2020-2021; Jan-Feb 2022;
Mar-Jun 2022; Jul-Nov 2022):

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
  the 2.5th and 97.5th percentiles. Estimates and intervals are not truncated.
- Assumption: the mean error in each period's reference reports applies to all
  cohort reports in that period, including those outside the reference sampling domain.

The `contrasts.csv` and `corrected_prevalence.csv` outputs also contain
`ppi_legacy378`, `ppi_new222` and `ppi_covered_domain600`. These use each reference
cohort separately, or weight the cohorts by the sampling frames they represent.
They show how much the results depend on reference provenance and are not the
primary analysis.

Primary rows: `method == "ppi_pooled600"`, `scenario == "reference_observed"`,
`model_surrogate == 0.5` in `outputs/calibration/`.

## Running

Python 3.10 or later.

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

Smoke test with synthetic data (no real data needed):

```bash
bash tests/run_synthetic.sh
```

With the study data, these scripts reproduce Tables S4, S5 and S7-S10 and the Figure 3 data
exactly (differences below 1e-13, floating point only). The F1 intervals reported in the
manuscript come from the separate model-evaluation step (2,000 within-period resamples,
seed 20261004), which is not part of this repository; `period_performance.csv` gives
close but not identical intervals.

## License and citation

Code: MIT License (see `LICENSE`). The prompt and schema are provided for reproducibility of the study. Citation: to be added after publication.
