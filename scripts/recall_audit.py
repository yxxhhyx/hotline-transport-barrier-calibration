#!/usr/bin/env python3
"""Stratified recall audit of candidates excluded at the first screening pass.

Input: one row per audited record with
  audit_stratum       stratum name
  audit_population_n  number of excluded candidates in that stratum
  final_scope         final audit label: transport_core, transport_related_noncore,
                      not_transport_target or uncertain
For each stratum the estimated total is N x (sample proportion), with the
stratified variance N^2 (1 - n/N) s^2 / n (zero when the stratum is fully
sampled). A partly sampled stratum needs at least 2 audited records, otherwise its
variance cannot be estimated and the script stops. A partly sampled stratum in
which a label was never (or always) observed has a plug-in variance of zero for
that label; such strata are flagged in the stratum output and printed, because the
normal-approximation interval then understates uncertainty. Estimated first-pass core recall = identified / (identified + missed),
where "identified" is the number of core reports found without the audit
(config: recall_audit.identified_core). Interval limits are mapped from the
normal-approximation interval of the missed-core total.
"""
from __future__ import annotations

import argparse
import json
import math

import pandas as pd

from common import file_record, load_config, read_columns

LABELS = ["transport_core", "transport_related_noncore", "not_transport_target", "uncertain"]


def estimate(group: pd.DataFrame, label: str) -> tuple[float, float, int]:
    n = int(group["audit_population_n"].iloc[0])
    m = len(group)
    y = (group["final_scope"] == label).astype(float)
    total = n * float(y.mean())
    if m > n:
        raise ValueError(f"stratum has {m} audited records but a population of {n}")
    if m < 2 and m < n:
        raise ValueError("a partly sampled stratum needs at least 2 audited records to estimate its variance")
    variance = 0.0 if m == n else n**2 * (1 - m / n) * float(y.var(ddof=1)) / m
    return total, variance, int(y.sum())


def interval(value: float, variance: float, upper: float) -> tuple[float, float]:
    se = math.sqrt(max(variance, 0.0))
    return max(0.0, value - 1.96 * se), min(upper, value + 1.96 * se)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    cfg = load_config(args.config)
    identified_core = int(cfg["recall_audit"]["identified_core"])
    out = cfg["output_dir"] / "recall_audit"
    out.mkdir(parents=True, exist_ok=True)

    audit = read_columns(cfg["files"]["recall_audit"], ["audit_stratum", "audit_population_n", "final_scope"]).fillna("")
    assert set(audit.final_scope) <= set(LABELS), "unexpected audit label"
    if audit.audit_stratum.str.strip().eq("").any():
        raise ValueError("recall audit: blank audit_stratum")
    pop = audit.groupby("audit_stratum").audit_population_n.unique()
    if (pop.map(len) != 1).any():
        raise ValueError("recall audit: audit_population_n must be identical within each stratum")
    if not all(str(v[0]).isdigit() and int(v[0]) > 0 for v in pop):
        raise ValueError("recall audit: audit_population_n must be a positive integer")
    if any(int(v[0]) < (audit.audit_stratum == s).sum() for s, v in pop.items()):
        raise ValueError("recall audit: a stratum has more audited records than its population")
    totals = {k: 0.0 for k in LABELS}
    variances = {k: 0.0 for k in LABELS}
    rows = []
    for stratum, group in audit.groupby("audit_stratum", sort=False):
        n_pop = int(group.audit_population_n.iloc[0])
        row = dict(audit_stratum=stratum, population_n=n_pop, sample_n=len(group), sampling_weight=n_pop / len(group))
        for label in LABELS:
            total, variance, observed = estimate(group, label)
            row[f"observed_{label}_n"] = observed
            row[f"estimated_{label}_n"] = total
            row[f"estimated_{label}_se"] = math.sqrt(variance)
            if label == "transport_core":
                row["core_variance_zero_from_sample"] = bool(variance == 0 and len(group) < n_pop)
            totals[label] += total
            variances[label] += variance
        rows.append(row)
    strata = pd.DataFrame(rows)
    strata.to_csv(out / "recall_audit_stratum_estimates.csv", index=False)
    for s in strata.loc[strata.core_variance_zero_from_sample, "audit_stratum"]:
        print(f"note: stratum {s!r} is partly sampled but has zero sample variance for transport_core")
    excluded_n = int(audit.drop_duplicates("audit_stratum").audit_population_n.astype(int).sum())
    cis = {k: interval(totals[k], variances[k], excluded_n) for k in LABELS}
    missed = totals["transport_core"]
    recall = identified_core / (identified_core + missed)
    recall_ci = (identified_core / (identified_core + cis["transport_core"][1]),
                 identified_core / (identified_core + cis["transport_core"][0]))
    observed_core = int((audit.final_scope == "transport_core").sum())
    summary = dict(audited_n=int(len(audit)), excluded_pool_n=excluded_n,
                   final_label_counts=audit.final_scope.value_counts().to_dict(),
                   estimated_totals=totals, estimated_totals_95ci={k: list(v) for k, v in cis.items()},
                   identified_core=identified_core, estimated_missed_core=missed,
                   first_pass_core_recall=recall, first_pass_core_recall_95ci=list(recall_ci),
                   observed_core_added_to_cohort=observed_core,
                   final_cohort_n=identified_core + observed_core,
                   input=file_record(cfg["files"]["recall_audit"]))
    (out / "recall_audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(f"missed core {missed:.1f} ({cis['transport_core'][0]:.1f}-{cis['transport_core'][1]:.1f}); "
          f"recall {recall:.1%} ({recall_ci[0]:.1%}-{recall_ci[1]:.1%})")


if __name__ == "__main__":
    main()
