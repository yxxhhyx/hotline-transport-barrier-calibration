#!/usr/bin/env python3
"""Figure 3: barrier locations by period (A) and model vs corrected contrasts (B, C).

Run calibration.py first; panels B and C read its contrasts.csv.
"""
from __future__ import annotations

import argparse

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from common import PERIOD_ORDER, classify_period, load_config, read_columns, wilson  # noqa: E402

PERIODS = list(PERIOD_ORDER)
PLAB = ["2016-2017", "2018-2019\n(baseline)", "2020-2021", "Jan-Feb 2022", "Mar-Jun 2022", "Jul-Nov 2022"]
GROUP = {"vehicle_dispatch": "ops", "crew_or_in_transit": "ops", "sending_facility": "fac",
         "receiving_facility": "fac", "community_or_policy": "pol", "unclear": "unc"}
CATS = [("ops", "Transport operations", "#a9b1b9"), ("fac", "Facility interfaces", "#4e7f7d"),
        ("pol", "Community or policy", "#c8ae84"), ("unc", "Unclear barrier location", "#d9d9d6")]
ROWS = [("intermediate_vs_baseline", "Jan 2020-Feb 2022\nvs baseline"),
        ("acute_vs_2020_2021", "Mar-Jun 2022\nvs 2020-2021"),
        ("acute_vs_baseline", "Mar-Jun 2022\nvs baseline"),
        ("recovery_vs_acute", "Jul-Nov 2022\nvs Mar-Jun 2022"),
        ("recovery_vs_baseline", "Jul-Nov 2022\nvs baseline")]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    cfg = load_config(args.config)
    out = cfg["output_dir"] / "figures"
    out.mkdir(parents=True, exist_ok=True)

    full = read_columns(cfg["files"]["production_labels"], ["event_date", "continuity_disruption", "blockage_locus"])
    full["p"] = classify_period(pd.to_datetime(full.event_date, format="mixed", errors="raise"))
    assert full.p.isin(PERIODS).all(), "reports outside the study window (1 Jun 2016 to 30 Nov 2022)"
    pos = full[full.continuity_disruption.eq("yes")].copy()
    pos["g"] = pos.blockage_locus.map(GROUP)
    assert pos.g.notna().all(), "barrier-positive reports need a known location group"
    a_rows = []
    for p in PERIODS:
        q = pos[pos.p.eq(p)]; n = len(q)
        for g, *_ in CATS:
            k = int(q.g.eq(g).sum()); lo, hi = wilson(k, n)
            a_rows.append(dict(period=p, group=g, k=k, n=n, pct=100 * k / n if n else float("nan"),
                               lo=100 * lo, hi=100 * hi))
    A = pd.DataFrame(a_rows)

    c = pd.read_csv(cfg["output_dir"] / "calibration" / "contrasts.csv")
    c = c[c.model_surrogate.eq(0.5)]
    b_rows = []
    for ep in ["continuity_disruption", "facility_interface"]:
        for name, _ in ROWS:
            m = c[(c.endpoint == ep) & (c.contrast == name) & (c.method == "model_auxiliary_mean")].iloc[0]
            p = c[(c.endpoint == ep) & (c.contrast == name) & (c.method == "ppi_pooled600")
                  & (c.scenario == "reference_observed")].iloc[0]
            b_rows.append(dict(endpoint=ep, contrast=name, model=100 * m.estimate, cal=100 * p.estimate,
                               lo=100 * p.ci_low, hi=100 * p.ci_high))
    B = pd.DataFrame(b_rows)

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
    fig = plt.figure(figsize=(7.2, 8.6))
    ax = fig.add_axes([0.2, 0.47, 0.73, 0.43])
    for i, p in enumerate(PERIODS):
        base = (len(PERIODS) - 1 - i) * 1.0
        for j, (g, _, col) in enumerate(CATS):
            rr = A[(A.period == p) & (A.group == g)].iloc[0]; y = base + 0.3 - j * 0.2
            ax.barh(y, rr.pct, height=0.16, color=col)
            ax.errorbar(rr.pct, y, xerr=[[rr.pct - rr.lo], [rr.hi - rr.pct]], fmt="none", ecolor="black",
                        lw=0.8, capsize=2)
            ax.text(rr.hi + 1.2, y, f"{rr.pct:.1f}%", va="center", fontsize=8.5)
    ns = [int(A[A.period == p].n.iloc[0]) for p in PERIODS]
    ax.set_yticks([(len(PERIODS) - 1 - i) for i in range(len(PERIODS))])
    ax.set_yticklabels([f"{lab}\n(n = {n:,})" for lab, n in zip(PLAB, ns)], fontsize=8.5)
    ax.set_xlim(0, 100); ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Share of barrier-positive reports, %")
    ax.grid(axis="x", color="#e5e5e5"); ax.set_axisbelow(True)
    for s in ["top", "right", "left"]:
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    fig.legend(handles=[Patch(color=col, label=lab) for _, lab, col in CATS], loc="upper center",
               bbox_to_anchor=(0.58, 0.985), ncol=2, frameon=False)
    fig.text(0.03, 0.955, "A", fontsize=13, weight="bold")

    for k, (ep, title, x0) in enumerate([("continuity_disruption", "Overall barriers", 0.2),
                                         ("facility_interface", "Facility barriers", 0.62)]):
        ax = fig.add_axes([x0, 0.11, 0.33, 0.27])
        q = B[B.endpoint == ep]
        for i, (name, _) in enumerate(ROWS):
            rr = q[q.contrast == name].iloc[0]; y = len(ROWS) - 1 - i
            ax.plot(rr.model, y + 0.14, "o", color="#7a7a7a", ms=5)
            ax.errorbar(rr.cal, y - 0.1, xerr=[[rr.cal - rr.lo], [rr.hi - rr.cal]], fmt="D", color="#4b37a6",
                        ms=5, lw=1.6)
        ax.axvline(0, color="#7a7a7a", lw=1)
        ax.axhspan(-0.5, 0.5, color="#f3f0fb", zorder=0)
        ax.set_ylim(-0.5, len(ROWS) - 0.5); ax.set_xlim(-45, 45); ax.set_xticks([-40, -20, 0, 20, 40])
        ax.set_yticks(range(len(ROWS)))
        ax.set_yticklabels([lab for _, lab in ROWS][::-1] if k == 0 else [], fontsize=8.3)
        ax.set_title(title, fontsize=9.5); ax.grid(axis="x", color="#e5e5e5"); ax.set_axisbelow(True)
        for s in ["top", "right"]:
            ax.spines[s].set_visible(False)
        ax.tick_params(axis="y", length=0)
        fig.text(x0 - (0.17 if k == 0 else 0.02), 0.395, "BC"[k], fontsize=13, weight="bold")
    fig.text(0.585, 0.06, "Difference per 100 reports, percentage points", ha="center")
    fig.legend(handles=[Line2D([0], [0], marker="o", color="#7a7a7a", lw=0, label="Model estimate"),
                        Line2D([0], [0], marker="D", color="#4b37a6", lw=1.6,
                               label="Corrected estimate (95% bootstrap CI)")],
               loc="lower center", bbox_to_anchor=(0.58, 0.0), ncol=2, frameon=False)
    fig.savefig(out / "Figure_3.png", dpi=300, facecolor="white")
    fig.savefig(out / "Figure_3.pdf", facecolor="white")
    A.to_csv(out / "figure3A_data.csv", index=False)
    B.to_csv(out / "figure3BC_data.csv", index=False)
    print(B.round(1).to_string())


if __name__ == "__main__":
    main()
