#!/usr/bin/env python3
"""Sensitivity analyses for reports outside the reference sampling domain.

Uses the primary estimator (identified endpoint, pooled reference residuals,
q = 0.5) and the same bootstrap draws as calibration.py, and writes:
  A. out-of-domain report counts by period and exclusion reason;
  B. calibrated contrasts in the full cohort and among in-domain reports, plus
     barriers without an identified facility location (overall minus facility);
  C. tipping-point differences in mean residual for out-of-domain reports;
  D. uncalibrated model proportions, full cohort and in-domain.

In-domain estimates keep the same reference residuals and replace the full-cohort
mean model score with the in-domain mean; combined periods use in-domain counts.
Tipping point: an out-of-domain mean residual differing by delta shifts a period
estimate by delta x out-of-domain share. The reported value is the delta at which
the nearer 95% limit of a contrast reaches zero.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

import calibration as cal
from common import file_record, load_config, read_columns

Q = 0.5
PERIODS = cal.PERIODS
GROUPS = cal.GROUPS
CONTRASTS = cal.CONTRASTS
# Ledger statuses that define the reference sampling domain.
IN_STATUS = {"eligible_not_selected", "eligible_with_automated_or_prepared_membership",
             "new222_selected", "legacy378_retained"}
REASONS = {
    "historical_completed_material_evidence_hold": "Completed annotation material from earlier project rounds",
    "historical_exposure_uncertain_hold": "Possible earlier exposure, not confirmable",
    "development_excluded": "Development set",
    "additional_documented_codebook_design_excluded": "Codebook design sample",
    "additional_documented_design_pilot_or_case_exposure_excluded": "Model pilot or case example",
    "normalized_text_duplicate_excluded": "Duplicate text",
    "old_frame_duplicate_or_other_exclusion": "Duplicate or other frame exclusion",
    "legacy_scope_exclusion_retained_outside_600": "Scope exclusion from earlier reference sample",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--bootstrap", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=2026100406)
    args = parser.parse_args()
    cfg = load_config(args.config)
    out = cfg["output_dir"] / "out_of_domain_sensitivity"
    out.mkdir(parents=True, exist_ok=True)

    full, val, prod_val = cal.load_inputs(cfg)
    boot_idx = cal.bootstrap_draws(val, args.bootstrap, args.seed)
    ledger = read_columns(cfg["files"]["exposure_ledger"], ["ticket_id", "current_frame_status"])
    missing = set(full.ticket_id) - set(ledger.ticket_id)
    if missing:
        raise ValueError(f"exposure ledger lacks {len(missing)} cohort report(s); every report needs a status")
    if not ledger.ticket_id.is_unique:
        raise ValueError("exposure ledger: ticket_id must be unique")
    full = full.merge(ledger, on="ticket_id", how="left", validate="one_to_one")
    if full.current_frame_status.isna().any():
        raise ValueError("exposure ledger: blank current_frame_status")
    unknown_status = sorted(set(full.current_frame_status) - IN_STATUS - set(REASONS))
    if unknown_status:
        raise ValueError(f"exposure ledger: undefined status value(s) {unknown_status}")
    full["in_domain"] = full.current_frame_status.isin(IN_STATUS)
    assert full.loc[full.ticket_id.isin(val.ticket_id), "in_domain"].all(), "all references must be in domain"

    per = full.analysis_period.to_numpy()
    n_all = np.array([(per == p).sum() for p in PERIODS])
    n_in = np.array([((per == p) & full.in_domain).sum() for p in PERIODS])
    n_out = n_all - n_in

    def calibrated(ep, mask):
        """(B+1) x 6 calibrated period proportions over cohort rows in mask."""
        fy = cal.endpoint(full, ep, "identified")
        hy = cal.endpoint(val, ep, "identified")
        my = cal.endpoint(prod_val, ep, "identified")
        fs, ms = np.nan_to_num(fy, nan=Q), np.nan_to_num(my, nan=Q)
        r = hy - ms
        m = np.empty((args.bootstrap + 1, len(PERIODS)))
        for j, p in enumerate(PERIODS):
            ix = np.flatnonzero(val.analysis_period.eq(p).to_numpy())
            bias = np.r_[np.nanmean(r[ix]), np.nanmean(r[boot_idx[:, ix]], axis=1)]
            m[:, j] = fs[(per == p) & mask].mean() + bias
        return m

    def group_value(mat, g, n):
        jj = np.array([PERIODS.index(p) for p in GROUPS[g]])
        return mat[:, jj] @ (n[jj] / n[jj].sum())

    def summarise(mat, n, label, name):
        rows = []
        for cname, a, b in CONTRASTS:
            d = group_value(mat, a, n) - group_value(mat, b, n)
            lo, hi = np.percentile(d[1:], [2.5, 97.5])
            rows.append(dict(analysis=label, endpoint=name, contrast=cname, period_a=a, period_b=b,
                             estimate_pp=100 * d[0], ci_low_pp=100 * lo, ci_high_pp=100 * hi))
        for g in GROUPS:
            v = group_value(mat, g, n); lo, hi = np.percentile(v[1:], [2.5, 97.5])
            rows.append(dict(analysis=label, endpoint=name, contrast="level", period_a=g, period_b="",
                             estimate_pp=100 * v[0], ci_low_pp=100 * lo, ci_high_pp=100 * hi))
        return rows

    allmask = np.ones(len(full), bool)
    inmask = full.in_domain.to_numpy()
    rows = []
    for label, mask, n in [("full_cohort", allmask, n_all), ("in_domain", inmask, n_in)]:
        c = calibrated("continuity_disruption", mask)
        f = calibrated("facility_interface", mask)
        rows += summarise(c, n, label, "overall_barrier")
        rows += summarise(f, n, label, "identified_facility_barrier")
        rows += summarise(c - f, n, label, "barrier_without_identified_facility_location")
    res = pd.DataFrame(rows)
    res.to_csv(out / "calibrated_contrasts_full_vs_in_domain.csv", index=False)

    epmap = {"continuity_disruption": "overall_barrier", "facility_interface": "identified_facility_barrier"}
    cc = []
    for label, mask in [("full_cohort", allmask), ("in_domain", inmask)]:
        for ep, name in epmap.items():
            y = cal.endpoint(full, ep, "identified")
            for p in PERIODS:
                yy = y[(per == p) & mask]; k = np.isfinite(yy)
                cc.append(dict(analysis=label, endpoint=name, period=p, n=len(yy), known=int(k.sum()),
                               positive=int(np.nansum(yy)), model_proportion_pct=100 * np.nanmean(yy)))
    pd.DataFrame(cc).to_csv(out / "model_uncalibrated_by_domain.csv", index=False)

    outside = full[~full.in_domain].copy()
    outside["reason"] = outside.current_frame_status.map(REASONS).fillna(outside.current_frame_status)
    tab = pd.crosstab(outside.reason, outside.analysis_period).reindex(columns=PERIODS, fill_value=0)
    tab["total"] = tab.sum(axis=1)
    tot = pd.DataFrame([n_out, n_all, np.round(100 * n_out / n_all, 1)],
                       index=["Out of domain, total", "All cohort reports", "Out of domain, %"], columns=PERIODS)
    tot["total"] = [n_out.sum(), n_all.sum(), round(100 * n_out.sum() / n_all.sum(), 1)]
    pd.concat([tab, tot]).to_csv(out / "out_of_domain_by_period_and_reason.csv")

    share = {g: n_out[[PERIODS.index(p) for p in GROUPS[g]]].sum() / n_all[[PERIODS.index(p) for p in GROUPS[g]]].sum()
             for g in GROUPS}
    tip = []
    full_res = res[res.analysis == "full_cohort"]
    for r in full_res[full_res.contrast != "level"].itertuples():
        sa, sb = share[r.period_a], share[r.period_b]
        excludes_zero = (r.ci_low_pp > 0) or (r.ci_high_pp < 0)
        bound = r.ci_low_pp if r.ci_low_pp > 0 else r.ci_high_pp
        row = dict(endpoint=r.endpoint, contrast=r.contrast, estimate_pp=r.estimate_pp, ci_low_pp=r.ci_low_pp,
                   ci_high_pp=r.ci_high_pp, out_share_a_pct=100 * sa, out_share_b_pct=100 * sb,
                   interval_excludes_zero=excludes_zero)
        for scen, k in [("delta_in_period_a_only", sa), ("delta_in_period_b_only", -sb),
                        ("opposite_deltas_in_a_and_b", sa + sb)]:
            # With no out-of-domain reports in the relevant period(s) no finite delta
            # can move the interval; report missing rather than +/-inf.
            row[f"tipping_delta_pp_{scen}"] = (-bound / k) if excludes_zero and k != 0 else np.nan
        row["tipping_note"] = ("" if (sa + sb) > 0 else
                               "no out-of-domain reports in either period: no finite tipping delta")
        for d in [-10, -5, 5, 10]:
            s = d * (sa + sb)
            row[f"opposite_delta_{d:+d}pp_estimate"] = r.estimate_pp + s
            row[f"opposite_delta_{d:+d}pp_ci"] = f"{r.ci_low_pp + s:.1f} to {r.ci_high_pp + s:.1f}"
        tip.append(row)
    pd.DataFrame(tip).to_csv(out / "out_of_domain_tipping_point.csv", index=False)

    meta = dict(bootstrap=args.bootstrap, seed=args.seed, auxiliary_score=Q, endpoint_mode="identified",
                n_in_domain=int(n_in.sum()), n_out_domain=int(n_out.sum()),
                period_counts=dict(zip(PERIODS, map(int, n_all))), in_domain_counts=dict(zip(PERIODS, map(int, n_in))),
                inputs=[file_record(cfg["files"][k]) for k in
                        ["production_labels", "reference_labels", "reference_key", "exposure_ledger"]])
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: meta[k] for k in ["n_in_domain", "n_out_domain"]}))


if __name__ == "__main__":
    main()
