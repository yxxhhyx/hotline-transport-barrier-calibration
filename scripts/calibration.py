#!/usr/bin/env python3
"""Period-specific residual calibration of LLM-derived report proportions.

Primary analysis (manuscript): endpoint mode "identified", method ppi_pooled600,
scenario reference_observed, auxiliary score q = 0.5.

For each analysis period p:
    calibrated_p = mean_full(score_q) + mean_reference(human - score_q)
where mean_full is over all cohort reports in period p and mean_reference is the
equal-weight mean over all human-reference reports in period p (both reference
cohorts pooled). Unknown model outcomes receive auxiliary score q in both terms;
labels are never changed. Combined periods are weighted by cohort report counts.

Uncertainty: paired bootstrap of reference reports within cohort x analysis-period
cells (achieved cell sizes preserved); cohort scores held fixed. The same draws are
used for every period, method, endpoint and contrast, so each contrast is computed
within each replicate. Percentile 95% intervals; in "identified" mode (all
manuscript rows) estimates and intervals are not truncated. In "latent" mode the
`estimate` and `ci_*` columns are constrained to [0, 1] because they are
reference-completion bounds; `estimate_unconstrained` keeps the raw value.

The covered-domain version treats the legacy reference reports as a census of
themselves, so its legacy residual is held fixed and only the new-cohort residual
is bootstrapped. Rogan-Gladen replicates with a nonpositive denominator are
undefined and dropped; `bootstrap_finite_fraction` reports how many remained.
Intervals are conditional on the reference labels (adjudication error is not
propagated).

Additional outputs (not the primary analysis): legacy-only, new-only and
covered-domain residual versions, a score-moment Rogan-Gladen comparator, q = 0/1
sensitivities, and, in "latent" mode, the unclear-location facility sensitivity.

No model calls are made and no labels are changed.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from common import (PERIOD_ORDER, REFERENCE_COHORTS, check_labels, check_unique, classify_period, file_record,
                    load_config, read_columns, wilson)

PERIODS = list(PERIOD_ORDER)
ACUTE = "acute_stress_2022_03_06"
GROUPS = {p: [p] for p in PERIODS}
GROUPS.update({"pandemic_2020_01_2022_02": PERIODS[2:4], "all_core": PERIODS})
CONTRASTS = [
    ("acute_vs_baseline", ACUTE, PERIODS[1]),
    ("acute_vs_2020_2021", ACUTE, PERIODS[2]),
    ("acute_vs_intermediate", ACUTE, "pandemic_2020_01_2022_02"),
    ("recovery_vs_acute", PERIODS[5], ACUTE),
    ("intermediate_vs_baseline", "pandemic_2020_01_2022_02", PERIODS[1]),
    ("2020_2021_vs_baseline", PERIODS[2], PERIODS[1]),
    ("recovery_vs_baseline", PERIODS[5], PERIODS[1]),
]
ENDPOINTS = ["continuity_disruption", "facility_interface"]
LEGACY, NEW = "legacy378", "new222"
FACILITY = ["sending_facility", "receiving_facility"]
NONFACILITY = ["vehicle_dispatch", "crew_or_in_transit", "community_or_policy"]


def endpoint(df: pd.DataFrame, name: str, mode: str) -> np.ndarray:
    """1 = positive, 0 = negative, NaN = unknown.

    continuity_disruption: yes -> 1, no_explicit_disruption -> 0, other -> NaN.
    facility_interface ("identified"): reported barrier at a sending or receiving
    facility; a barrier with unclear location is 0 (not identified as facility).
    In "latent" mode a barrier with unclear location stays NaN (sensitivity only).
    """
    continuity = df.continuity_disruption
    result = np.full(len(df), np.nan)
    result[continuity.eq("no_explicit_disruption")] = 0
    if name == "continuity_disruption":
        result[continuity.eq("yes")] = 1
    else:
        result[continuity.eq("yes") & df.blockage_locus.isin(FACILITY)] = 1
        result[continuity.eq("yes") & df.blockage_locus.isin(NONFACILITY)] = 0
        if mode == "identified":
            result[continuity.eq("yes") & df.blockage_locus.eq("unclear")] = 0
    return result


def ratio(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return np.divide(a, b, out=np.full(np.broadcast_shapes(a.shape, b.shape), np.nan), where=b != 0)


def ci(x):
    x = np.asarray(x)
    finite = x[np.isfinite(x)]
    return tuple(np.percentile(finite, [2.5, 97.5])) if len(finite) else (np.nan, np.nan)


def metrics(h, m, convention):
    h, m = np.asarray(h), np.asarray(m)
    if convention == "legacy_unclear_as_negative_for_comparison":
        h, m = np.nan_to_num(h), np.nan_to_num(m)
    keep = np.isfinite(h)
    if convention == "resolved_pairs":
        keep &= np.isfinite(m)
    h, m = h[keep], m[keep]
    tp, tn = int(((h == 1) & (m == 1)).sum()), int(((h == 0) & (m == 0)).sum())
    fp, fn = int(((h == 0) & (m == 1)).sum()), int(((h == 1) & (m == 0)).sum())
    ap, an = int(((h == 1) & ~np.isfinite(m)).sum()), int(((h == 0) & ~np.isfinite(m)).sum())
    return dict(n_scored=len(h), TP=tp, TN=tn, FP=fp, FN=fn,
                abstain_gold_positive=ap, abstain_gold_negative=an,
                precision=float(ratio(tp, tp + fp)), recall=float(ratio(tp, tp + fn + ap)),
                specificity=float(ratio(tn, tn + fp + an)),
                f1=float(ratio(2 * tp, 2 * tp + fp + fn + ap)),
                accuracy=float(ratio(tp + tn, len(h))))


def boot_metrics(h, m, draws, convention):
    hb, mb = h[draws], m[draws]
    if convention == "legacy_unclear_as_negative_for_comparison":
        hb, mb = np.nan_to_num(hb), np.nan_to_num(mb)
    keep = np.isfinite(hb)
    if convention == "resolved_pairs":
        keep &= np.isfinite(mb)
    tp = ((hb == 1) & (mb == 1) & keep).sum(1)
    tn = ((hb == 0) & (mb == 0) & keep).sum(1)
    fp = ((hb == 0) & (mb == 1) & keep).sum(1)
    fn = ((hb == 1) & (mb != 1) & keep).sum(1)
    return ratio(2 * tp, 2 * tp + fp + fn), ratio(tp + tn, keep.sum(1))


def load_inputs(cfg: dict):
    """Return the cohort, the matched reference table and its production-label view."""
    f = cfg["files"]
    label_cols = ["ticket_id", "continuity_disruption", "blockage_locus"]
    full = read_columns(f["production_labels"], label_cols + ["event_date"])
    reference = read_columns(f["reference_labels"], label_cols, optional=["reference_status"])
    key = read_columns(f["reference_key"], ["ticket_id", "cohort"])
    for df, name in [(full, "production_labels"), (reference, "reference_labels"), (key, "reference_key")]:
        check_unique(df, name)
    check_labels(full, "production_labels")
    check_labels(reference, "reference_labels", human=True)
    if set(reference.ticket_id) != set(key.ticket_id):
        raise ValueError("reference_labels and reference_key must list the same reports")
    if set(key.cohort) != REFERENCE_COHORTS:
        raise ValueError(f"reference_key cohorts must be exactly {sorted(REFERENCE_COHORTS)}")
    if full.event_date.isna().any():
        raise ValueError("production_labels: blank event_date (dates must be backfilled before this step)")
    if "reference_status" in reference:
        assert reference.reference_status.eq("available").all()
    full["analysis_period"] = classify_period(pd.to_datetime(full.event_date, format="mixed", errors="raise"))
    assert set(full.analysis_period) <= set(PERIODS), "reports outside the study window"
    assert set(PERIODS) <= set(full.analysis_period), "every analysis period needs cohort reports"
    val = reference.merge(key[["ticket_id", "cohort"]], on="ticket_id", validate="one_to_one")
    val = val.merge(full[["ticket_id", "analysis_period", "continuity_disruption", "blockage_locus"]],
                    on="ticket_id", suffixes=("", "_production"), validate="one_to_one")
    assert len(val) == len(reference), "every reference report must be in the cohort"
    for cohort in sorted(REFERENCE_COHORTS):
        missing = set(PERIODS) - set(val.analysis_period[val.cohort.eq(cohort)])
        assert not missing, f"reference cohort {cohort} has no reports in {sorted(missing)}"
    prod_val = val.rename(columns={"continuity_disruption": "human_continuity",
                                   "blockage_locus": "human_locus",
                                   "continuity_disruption_production": "continuity_disruption",
                                   "blockage_locus_production": "blockage_locus"})
    return full, val, prod_val


def bootstrap_draws(val: pd.DataFrame, n_boot: int, seed: int) -> np.ndarray:
    """Paired resampling of reference rows within cohort x analysis-period cells."""
    rng = np.random.default_rng(seed)
    boot_idx = np.empty((n_boot, len(val)), dtype=int)
    for _, cell in val.groupby(["cohort", "analysis_period"], sort=True):
        idx = cell.index.to_numpy()
        boot_idx[:, idx] = rng.choice(idx, size=(n_boot, len(idx)), replace=True)
    return boot_idx


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--bootstrap", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=2026100406)
    parser.add_argument("--endpoint-mode", choices=["identified", "latent"], default="identified")
    args = parser.parse_args()
    mode = args.endpoint_mode
    cfg = load_config(args.config)
    out = cfg["output_dir"] / ("calibration" if mode == "identified" else "calibration_latent_sensitivity")
    out.mkdir(parents=True, exist_ok=True)

    full, val, prod_val = load_inputs(cfg)
    frame = read_columns(cfg["files"]["new_sampling_frame"], ["ticket_id"]).merge(
        full[["ticket_id", "analysis_period"]], on="ticket_id", validate="one_to_one")
    legacy_ids = set(val.loc[val.cohort.eq(LEGACY), "ticket_id"])
    assert not set(frame.ticket_id) & legacy_ids
    assert set(val.loc[val.cohort.eq(NEW), "ticket_id"]) <= set(frame.ticket_id)
    old_frame_ids = None
    if cfg["files"].get("old_sampling_frame"):
        old_frame_ids = set(read_columns(cfg["files"]["old_sampling_frame"], ["ticket_id"]).ticket_id)

    n_full = np.array([full.analysis_period.eq(p).sum() for p in PERIODS])
    n_frame = np.array([frame.analysis_period.eq(p).sum() for p in PERIODS])
    n_legacy = np.array([((val.analysis_period == p) & (val.cohort == LEGACY)).sum() for p in PERIODS])
    n_new = np.array([((val.analysis_period == p) & (val.cohort == NEW)).sum() for p in PERIODS])
    design = []
    for i, p in enumerate(PERIODS):
        row = dict(period=p, full_n=n_full[i], reference_n=n_legacy[i] + n_new[i], legacy_n=n_legacy[i],
                   new_n=n_new[i], new_residual_frame_n=n_frame[i], covered_domain_n=n_frame[i] + n_legacy[i],
                   uncovered_n=n_full[i] - n_frame[i] - n_legacy[i])
        if old_frame_ids is not None:
            row["old_frame_n"] = full[full.analysis_period.eq(p)].ticket_id.isin(old_frame_ids).sum()
        design.append(row)
    pd.DataFrame(design).to_csv(out / "sampling_coverage.csv", index=False)

    boot_idx = bootstrap_draws(val, args.bootstrap, args.seed)
    group_ix = {g: np.array([PERIODS.index(p) for p in ps]) for g, ps in GROUPS.items()}
    counts, performance, estimates, contrasts, score_rates = [], [], [], [], []
    # ppi_pooled600 is the primary method; the others are provenance sensitivities.
    ppi_methods = {"ppi_pooled600": "all", "ppi_legacy378": LEGACY, "ppi_new222": NEW,
                   "ppi_covered_domain600": "covered"}
    for ep in ENDPOINTS:
        fy, hy, my = endpoint(full, ep, mode), endpoint(val, ep, mode), endpoint(prod_val, ep, mode)
        if mode == "identified":
            assert np.isfinite(hy).all(), "human-reference endpoints must all be known"
        for g, ps in GROUPS.items():
            yy = fy[full.analysis_period.isin(ps).to_numpy()]
            positive, unknown = int(np.nansum(yy)), int(np.isnan(yy).sum())
            known = len(yy) - unknown
            lo, hi = wilson(positive, known)
            counts.append(dict(endpoint=ep, period=g, full_n=len(yy), positive=positive, negative=known - positive,
                               unresolved=unknown, resolved_n=known,
                               completecase_prevalence=positive / known if known else np.nan,
                               completecase_ci_low=lo, completecase_ci_high=hi,
                               allcore_bound_low=positive / len(yy), allcore_bound_high=(positive + unknown) / len(yy),
                               numeric_midpoint=(positive + .5 * unknown) / len(yy)))
            for cohort in ["all", LEGACY, NEW]:
                vi = val.analysis_period.isin(ps).to_numpy()
                if cohort != "all":
                    vi = vi & val.cohort.eq(cohort).to_numpy()
                ix = np.flatnonzero(vi)
                conventions = (["gold_resolved_abstention_penalized"] if mode == "identified" else
                               ["gold_resolved_abstention_penalized", "resolved_pairs",
                                "legacy_unclear_as_negative_for_comparison"])
                for convention in conventions:
                    row = metrics(hy[ix], my[ix], convention)
                    f1b, accb = boot_metrics(hy, my, boot_idx[:, ix], convention)
                    flo, fhi = ci(f1b); alo, ahi = ci(accb)
                    performance.append(dict(endpoint=ep, cohort=cohort, period=g, convention=convention,
                                            n_reference=len(ix), n_gold_resolved=int(np.isfinite(hy[ix]).sum()),
                                            n_gold_unresolved=int(np.isnan(hy[ix]).sum()),
                                            n_model_resolved=int(np.isfinite(my[ix]).sum()),
                                            n_pairs=int((np.isfinite(hy[ix]) & np.isfinite(my[ix])).sum()),
                                            f1_ci_low=flo, f1_ci_high=fhi, accuracy_ci_low=alo,
                                            accuracy_ci_high=ahi, **row))
        for model_q in [0.0, 0.5, 1.0]:
            fs, ms = np.nan_to_num(fy, nan=model_q), np.nan_to_num(my, nan=model_q)
            full_mean = np.array([fs[full.analysis_period.eq(p)].mean() for p in PERIODS])
            arrays = {}
            for method, source in ppi_methods.items():
                scenarios = ([("reference_observed", None)] if mode == "identified" else
                             [("reference_lower", 0.), ("reference_midpoint", .5), ("reference_upper", 1.),
                              ("reference_completecase", None)])
                for scenario, human_q in scenarios:
                    if mode == "latent" and ep == "continuity_disruption" and scenario != "reference_midpoint":
                        continue
                    if source != "all" and model_q != .5:
                        continue
                    matrix = np.empty((args.bootstrap + 1, len(PERIODS)))
                    residual = hy - ms if human_q is None else np.nan_to_num(hy, nan=human_q) - ms
                    for j, p in enumerate(PERIODS):
                        vi = val.analysis_period.eq(p).to_numpy()
                        if source in [LEGACY, NEW]:
                            vi = vi & val.cohort.eq(source).to_numpy()
                        if source != "covered":
                            ix = np.flatnonzero(vi)
                            bias = np.r_[np.nanmean(residual[ix]), np.nanmean(residual[boot_idx[:, ix]], axis=1)]
                        else:
                            # Legacy references counted as themselves; new references
                            # represent the new sampling frame of that period.
                            li = np.flatnonzero(vi & val.cohort.eq(LEGACY).to_numpy())
                            ni = np.flatnonzero(vi & val.cohort.eq(NEW).to_numpy())
                            lb = np.nanmean(residual[li])
                            nb = np.r_[np.nanmean(residual[ni]), np.nanmean(residual[boot_idx[:, ni]], axis=1)]
                            bias = (n_legacy[j] * lb + n_frame[j] * nb) / (n_legacy[j] + n_frame[j])
                        matrix[:, j] = full_mean[j] + bias
                    arrays[(method, scenario)] = matrix
            # Score-moment Rogan-Gladen comparator: (mean_full(score) - f0) / (f1 - f0),
            # f0/f1 = reference mean score among human negatives/positives. The acute
            # period is fitted separately; all other periods are pooled.
            rg_matrix = np.empty((args.bootstrap + 1, len(PERIODS)))
            rg_fit_domain, rg_domain_n = {}, {}
            for domain, ps in [("acute", [ACUTE]), ("nonacute", [p for p in PERIODS if p != ACUTE])]:
                ix = np.flatnonzero(val.analysis_period.isin(ps).to_numpy())
                ib = np.vstack([ix, boot_idx[:, ix]])
                hb, sb = hy[ib], ms[ib]
                f0 = ratio(np.where(hb == 0, sb, 0).sum(1), (hb == 0).sum(1))
                f1 = ratio(np.where(hb == 1, sb, 0).sum(1), (hb == 1).sum(1))
                den = f1 - f0
                for p in ps:
                    j = PERIODS.index(p)
                    rg_matrix[:, j] = np.where(den > 0, (full_mean[j] - f0) / den, np.nan)
                rg_domain_n[domain] = len(ix)
                rg_fit_domain.update({p: domain for p in ps})
                score_rates.append(dict(endpoint=ep, model_surrogate=model_q, domain=domain, n_reference=len(ix),
                                        gold_resolved_n=int(np.isfinite(hy[ix]).sum()),
                                        score_mean_gold_negative=f0[0], score_mean_gold_positive=f1[0],
                                        denominator=den[0],
                                        nonpositive_bootstrap_denominator_fraction=float(np.mean(den[1:] <= 0))))
            arrays[("rogan_gladen_pooled600", "reference_completecase")] = rg_matrix
            # Uncorrected model mean over the fixed cohort; no sampling interval.
            arrays[("model_auxiliary_mean", "not_applicable")] = np.tile(full_mean, (args.bootstrap + 1, 1))
            for (method, scenario), raw in list(arrays.items()):
                if scenario == "reference_lower":
                    arrays[(method, "reference_bounds")] = arrays[(method, "reference_midpoint")]
            for (method, scenario), raw in arrays.items():
                constrained = np.clip(raw, 0, 1)
                bounded = raw if mode == "identified" else constrained
                interval = "reference_completion_envelope" if scenario == "reference_bounds" else "calibration_bootstrap"
                # Reference reports actually used by this method (one cohort for
                # the single-cohort versions, both otherwise).
                used = np.ones(len(val), bool)
                if ppi_methods.get(method) in (LEGACY, NEW):
                    used = val.cohort.eq(ppi_methods[method]).to_numpy()
                elif method == "model_auxiliary_mean":
                    used = np.zeros(len(val), bool)

                def ref_n(g, resolved=False):
                    m = used & val.analysis_period.isin(GROUPS[g]).to_numpy()
                    return int((m & np.isfinite(hy)).sum() if resolved else m.sum())

                for g, jj in group_ix.items():
                    weights = n_full[jj] / n_full[jj].sum()
                    values = bounded[:, jj] @ weights
                    raw_values = raw[:, jj] @ weights
                    lower = upper = values
                    if scenario == "reference_bounds":
                        lower = np.clip(arrays[(method, "reference_lower")], 0, 1)[:, jj] @ weights
                        upper = np.clip(arrays[(method, "reference_upper")], 0, 1)[:, jj] @ weights
                    low = ci(lower[1:])[0]; high = ci(upper[1:])[1]
                    constrained_values = constrained[:, jj] @ weights
                    clo, chi = ci(constrained_values[1:])
                    point = values[0]
                    if scenario == "reference_bounds":
                        # Envelope rows: point = midpoint of the final (constrained) bounds;
                        # the bootstrap of the midpoint is not an interval for this row.
                        point = (lower[0] + upper[0]) / 2
                        clo = chi = np.nan
                    if method == "model_auxiliary_mean":
                        low = high = clo = chi = np.nan
                    rg_n = (sum(rg_domain_n[d] for d in {rg_fit_domain[p] for p in GROUPS[g]})
                            if method == "rogan_gladen_pooled600" else np.nan)
                    estimates.append(dict(
                        rg_fit_reference_n=rg_n,
                        endpoint=ep, method=method, scenario=scenario, model_surrogate=model_q, period=g,
                        full_n=int(n_full[jj].sum()), reference_n=ref_n(g),
                        reference_gold_resolved_n=ref_n(g, resolved=True),
                        estimate=point, estimate_unconstrained=raw_values[0], bound_low=lower[0],
                        bound_high=upper[0], estimate_constrained=constrained_values[0],
                        ci_low_constrained=clo, ci_high_constrained=chi, ci_low=low, ci_high=high,
                        bootstrap_finite_fraction=float(np.mean(np.isfinite(values[1:]))),
                        bootstrap_out_of_range_fraction=float(np.mean((raw_values[1:] < 0) | (raw_values[1:] > 1))),
                        unit="proportion", denominator="all_core_tickets", interval=interval))
                for name, a, b in CONTRASTS:
                    ja, jb = group_ix[a], group_ix[b]
                    wa, wb = n_full[ja] / n_full[ja].sum(), n_full[jb] / n_full[jb].sum()
                    av, bv = bounded[:, ja] @ wa, bounded[:, jb] @ wb
                    delta = av - bv; lower = upper = delta
                    if scenario == "reference_bounds":
                        lows = np.clip(arrays[(method, "reference_lower")], 0, 1)
                        highs = np.clip(arrays[(method, "reference_upper")], 0, 1)
                        lower = lows[:, ja] @ wa - highs[:, jb] @ wb
                        upper = highs[:, ja] @ wa - lows[:, jb] @ wb
                    low = ci(lower[1:])[0]; high = ci(upper[1:])[1]
                    raw_delta = raw[:, ja] @ wa - raw[:, jb] @ wb
                    constrained_delta = constrained[:, ja] @ wa - constrained[:, jb] @ wb
                    clo, chi = ci(constrained_delta[1:])
                    point = delta[0]
                    if scenario == "reference_bounds":
                        point = (lower[0] + upper[0]) / 2
                        clo = chi = np.nan
                    if method == "model_auxiliary_mean":
                        low = high = clo = chi = np.nan
                    row = dict(endpoint=ep, method=method, scenario=scenario, model_surrogate=model_q,
                               contrast=name, period_a=a, period_b=b, estimate=point, bound_low=lower[0],
                               bound_high=upper[0], estimate_unconstrained=raw_delta[0],
                               estimate_constrained=constrained_delta[0], ci_low_constrained=clo,
                               ci_high_constrained=chi, ci_low=low, ci_high=high, unit="proportion_difference",
                               n_full_a=int(n_full[ja].sum()), n_full_b=int(n_full[jb].sum()),
                               reference_n_a=ref_n(a), reference_n_b=ref_n(b),
                               bootstrap_finite_fraction=float(np.mean(np.isfinite(delta[1:]))),
                               denominator="all_core_tickets", interval=interval)
                    if mode == "latent":
                        rv = ratio(av, bv); rlo, rhi = ci(rv[1:])
                        row.update(ratio=rv[0], ratio_ci_low=rlo, ratio_ci_high=rhi)
                    contrasts.append(row)

    count_df = pd.DataFrame(counts)
    # Uncorrected complete-case contrasts (known model outcomes only), Wald intervals.
    complete = []
    for ep in ENDPOINTS:
        tab = count_df[count_df.endpoint.eq(ep)].set_index("period")
        for name, a, b in CONTRASTS:
            x, y = tab.loc[a], tab.loc[b]
            p, q = x.completecase_prevalence, y.completecase_prevalence
            se = np.sqrt(p * (1 - p) / x.resolved_n + q * (1 - q) / y.resolved_n)
            # Ratio of proportions (Table S5 "Raw RR") with a log-scale Wald interval.
            rr = p / q if q > 0 else np.nan
            se_log = np.sqrt((1 - p) / x.positive + (1 - q) / y.positive) if x.positive and y.positive else np.nan
            complete.append(dict(endpoint=ep, method="model_completecase", contrast=name, period_a=a, period_b=b,
                                 estimate=p - q, ci_low=p - q - 1.96 * se, ci_high=p - q + 1.96 * se,
                                 positive_a=int(x.positive), positive_b=int(y.positive), rr=rr,
                                 rr_ci_low=rr * np.exp(-1.96 * se_log), rr_ci_high=rr * np.exp(1.96 * se_log),
                                 unit="proportion_difference", denominator="model_endpoint_resolved_tickets",
                                 n_resolved_a=x.resolved_n, n_resolved_b=y.resolved_n,
                                 interval="wald_normal_approximation_not_calibrated"))
    for name, df in [("endpoint_counts", count_df), ("period_performance", pd.DataFrame(performance)),
                     ("corrected_prevalence", pd.DataFrame(estimates)), ("contrasts", pd.DataFrame(contrasts)),
                     ("model_completecase_contrasts", pd.DataFrame(complete)),
                     ("rogan_gladen_score_rates", pd.DataFrame(score_rates))]:
        df.to_csv(out / f"{name}.csv", index=False)

    sources = [cfg["files"][k] for k in ["production_labels", "reference_labels", "reference_key",
                                          "new_sampling_frame", "old_sampling_frame"] if cfg["files"].get(k)]
    meta = dict(endpoint_mode=mode, bootstrap=args.bootstrap, seed=args.seed,
                primary_rows="method=ppi_pooled600, scenario=reference_observed, model_surrogate=0.5 (identified mode)",
                n_cohort=int(len(full)), n_reference=int(len(val)),
                n_reference_by_cohort=val.cohort.value_counts().to_dict(),
                n_new_sampling_frame=int(len(frame)),
                bootstrap_design="paired reference rows within cohort x analysis-period cells; cohort scores fixed",
                versions=dict(numpy=np.__version__, pandas=pd.__version__),
                inputs=[file_record(p) for p in sources])
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": out.name, "n_estimates": len(estimates), "n_contrasts": len(contrasts)}, indent=2))


if __name__ == "__main__":
    main()
