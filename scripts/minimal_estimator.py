#!/usr/bin/env python3
"""Minimal, self-contained version of the primary estimator, for reading and checking.

Reproduces the primary rows of calibration.py (method ppi_pooled600, scenario
reference_observed, q = 0.5, identified endpoint) without the sensitivity analyses:

    corrected_p = mean over cohort reports in p of score
                + mean over reference reports in p of (human label - score)

score = model label (1/0), or q = 0.5 when the model outcome is unknown.
Bootstrap: resample reference reports within reference-cohort x period cells;
cohort scores are fixed; contrasts are computed inside each replicate.
tests/test_units.py checks that the output equals calibration.py.
"""
import argparse

import numpy as np
import pandas as pd

from common import PERIOD_ORDER as P, REFERENCE_COHORTS, check_labels, check_unique, classify_period, load_config

FACILITY = {"sending_facility", "receiving_facility"}
# The 6 contrasts of Table S5 (period indices into P).
CONTRASTS = {"acute_vs_baseline": ([4], [1]), "acute_vs_2020_2021": ([4], [2]),
             "acute_vs_intermediate": ([4], [2, 3]), "recovery_vs_acute": ([5], [4]),
             "intermediate_vs_baseline": ([2, 3], [1]), "recovery_vs_baseline": ([5], [1])}


def score(df, endpoint, q=0.5):
    """Overall barrier: yes = 1, no_explicit_disruption = 0. Facility barrier: yes at a
    sending/receiving facility = 1, any other known outcome = 0. Unknown -> q.
    Input values are validated by common.check_labels, so "unknown" is the only
    non-known barrier status that can reach this function."""
    yes = df.continuity_disruption.eq("yes")
    y = yes & df.blockage_locus.isin(FACILITY) if endpoint == "facility_interface" else yes
    return np.where(df.continuity_disruption.eq("unknown"), q, y.astype(float))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--bootstrap", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=2026100406)
    args = ap.parse_args()
    f = load_config(args.config)["files"]
    cols = ["ticket_id", "continuity_disruption", "blockage_locus"]
    full = pd.read_csv(f["production_labels"], dtype=str)[cols + ["event_date"]]
    human_in = pd.read_csv(f["reference_labels"], dtype=str)[cols]
    key = pd.read_csv(f["reference_key"], dtype=str)[["ticket_id", "cohort"]]
    # Same input checks as calibration.py.
    for df, name in [(full, "production_labels"), (human_in, "reference_labels"), (key, "reference_key")]:
        check_unique(df, name)
    check_labels(full, "production_labels")
    check_labels(human_in, "reference_labels", human=True)
    if set(human_in.ticket_id) != set(key.ticket_id) or set(key.cohort) != REFERENCE_COHORTS:
        raise ValueError("reference_key must list every reference report, with both reference cohorts")
    full["period"] = classify_period(pd.to_datetime(full.event_date, format="mixed"))
    if full.period.eq("outside").any():
        raise ValueError("reports outside the study window")
    ref = (human_in.merge(key, on="ticket_id", validate="one_to_one")
           .merge(full[cols + ["period"]], on="ticket_id", suffixes=("_human", ""), validate="one_to_one"))
    if len(ref) != len(human_in):
        raise ValueError("every reference report must be in the cohort")
    human = ref[["continuity_disruption_human", "blockage_locus_human"]].rename(columns=lambda c: c[:-6])
    # Same bootstrap draws as calibration.py: one index matrix, cells in sorted order.
    rng = np.random.default_rng(args.seed)
    draws = np.empty((args.bootstrap, len(ref)), dtype=int)
    for _, cell in ref.groupby(["cohort", "period"], sort=True):
        draws[:, cell.index] = rng.choice(cell.index.to_numpy(), size=(args.bootstrap, len(cell)))
    n = np.array([full.period.eq(p).sum() for p in P])
    rows = []
    for ep in ["continuity_disruption", "facility_interface"]:
        resid = score(human, ep) - score(ref, ep)            # human labels are never unknown
        est = np.empty((args.bootstrap + 1, len(P)))         # row 0 = point estimate
        for j, p in enumerate(P):
            ix = np.flatnonzero(ref.period.eq(p))
            est[:, j] = score(full[full.period.eq(p)], ep).mean() + np.r_[resid[ix].mean(), resid[draws[:, ix]].mean(1)]
        for name, (a, b) in CONTRASTS.items():
            d = est[:, a] @ (n[a] / n[a].sum()) - est[:, b] @ (n[b] / n[b].sum())
            lo, hi = np.percentile(d[1:], [2.5, 97.5])
            rows.append(dict(endpoint=ep, contrast=name, estimate=d[0], ci_low=lo, ci_high=hi))
    out = pd.DataFrame(rows)
    print((out.set_index(["endpoint", "contrast"]) * 100).round(2).to_string())  # percentage points
    return out


if __name__ == "__main__":
    main()
