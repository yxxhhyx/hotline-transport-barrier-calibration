#!/usr/bin/env python3
"""Write a small, entirely synthetic dataset with the input formats the scripts expect.

No real report, identifier or label is used. Ticket IDs are of the form SYN000001.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "synthetic_data"
rng = np.random.default_rng(1)

WINDOWS = [("2016-06-01", "2017-12-31", 300), ("2018-01-01", "2019-12-31", 450), ("2020-01-01", "2021-12-31", 500),
           ("2022-01-01", "2022-02-28", 80), ("2022-03-01", "2022-06-30", 450), ("2022-07-01", "2022-11-30", 150)]
P_BARRIER = [0.55, 0.5, 0.5, 0.45, 0.75, 0.45]
P_FACILITY = [0.1, 0.1, 0.25, 0.3, 0.45, 0.3]
LOCI = ["vehicle_dispatch", "crew_or_in_transit", "community_or_policy", "unclear"]


def draw_label(i_period):
    if rng.random() < 0.003:
        return "unknown", "not_applicable"
    if rng.random() > P_BARRIER[i_period]:
        return "no_explicit_disruption", "not_applicable"
    if rng.random() < P_FACILITY[i_period]:
        return "yes", rng.choice(["sending_facility", "receiving_facility"])
    return "yes", rng.choice(LOCI, p=[0.6, 0.2, 0.15, 0.05])


def main():
    OUT.mkdir(exist_ok=True)
    rows, k = [], 0
    for i, (start, end, n) in enumerate(WINDOWS):
        days = pd.date_range(start, end, freq="D")
        for _ in range(n):
            k += 1
            truth = draw_label(i)
            # Model errs more often in the acute period.
            pred = truth if rng.random() > (0.25 if i == 4 else 0.12) else draw_label(min(i + 1, 5) if i == 4 else i)
            rows.append(dict(ticket_id=f"SYN{k:06d}", event_date=days[rng.integers(len(days))].strftime("%Y-%m-%d 10:00:00"),
                             period_index=i, true_continuity=truth[0], true_locus=truth[1],
                             continuity_disruption=pred[0], blockage_locus=pred[1]))
    full = pd.DataFrame(rows)
    full[["ticket_id", "event_date", "continuity_disruption", "blockage_locus"]].to_csv(
        OUT / "production_labels.csv", index=False)

    # Reference: legacy and new cohorts sampled within periods; human labels = truth with known status.
    known = full[full.true_continuity != "unknown"]
    ledger = pd.DataFrame({"ticket_id": full.ticket_id, "current_frame_status": "eligible_not_selected"})
    out_ix = known.groupby("period_index").sample(frac=0.25, random_state=2).index
    ledger.loc[ledger.ticket_id.isin(full.loc[out_ix, "ticket_id"]), "current_frame_status"] = \
        rng.choice(["development_excluded", "historical_exposure_uncertain_hold"], size=len(out_ix))
    # One eligibility mask for the ledger and the sampling frame: every report not
    # marked out of domain is in domain. References need a known human label.
    eligible = full[~full.index.isin(out_ix)]
    legacy = eligible[eligible.true_continuity != "unknown"].groupby("period_index").sample(n=30, random_state=3)
    rest = eligible.drop(legacy.index)
    new = rest[rest.true_continuity != "unknown"].groupby("period_index").sample(n=15, random_state=4)
    ledger.loc[ledger.ticket_id.isin(legacy.ticket_id), "current_frame_status"] = "legacy378_retained"
    ledger.loc[ledger.ticket_id.isin(new.ticket_id), "current_frame_status"] = "new222_selected"
    ref = pd.concat([legacy.assign(cohort="legacy378"), new.assign(cohort="new222")])
    ref[["ticket_id", "true_continuity", "true_locus"]].rename(
        columns={"true_continuity": "continuity_disruption", "true_locus": "blockage_locus"}).assign(
        reference_status="available").to_csv(OUT / "reference_labels.csv", index=False)
    ref[["ticket_id", "cohort"]].to_csv(OUT / "reference_key.csv", index=False)
    rest[["ticket_id"]].to_csv(OUT / "new_sampling_frame.csv", index=False)
    ledger.to_csv(OUT / "exposure_ledger.csv", index=False)

    # Recall audit: three strata of excluded candidates.
    audit = []
    for stratum, pop, n, p_core in [("uncertain", 10, 10, 0.3), ("classifier_core", 300, 80, 0.06),
                                    ("classifier_unrelated", 2000, 60, 0.02)]:
        for _ in range(n):
            label = "transport_core" if rng.random() < p_core else rng.choice(
                ["transport_related_noncore", "not_transport_target"])
            audit.append(dict(audit_stratum=stratum, audit_population_n=pop, final_scope=label))
    audit = pd.DataFrame(audit)
    audit.to_csv(OUT / "recall_audit.csv", index=False)
    # The synthetic cohort = first-pass core + recovered audit core, as in the study.
    cfg_path = HERE / "config_synthetic.json"
    cfg = json.loads(cfg_path.read_text())
    cfg["recall_audit"]["identified_core"] = int(len(full) - (audit.final_scope == "transport_core").sum())
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n")
    in_domain = ledger.current_frame_status.isin(["eligible_not_selected", "legacy378_retained", "new222_selected"])
    assert in_domain.sum() == len(rest) + len(legacy), "ledger and sampling frame disagree"
    print(f"synthetic cohort {len(full)}, reference {len(ref)}, written to {OUT.name}/")


if __name__ == "__main__":
    main()
