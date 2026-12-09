#!/usr/bin/env python3
"""Hand-checkable unit tests and edge cases.

Run with `python3 tests/test_units.py` (or `pytest tests/`). Each test builds a tiny
dataset whose answer can be worked out on paper, runs the real scripts on it, and
compares the output with the hand calculation.
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import calibration as cal  # noqa: E402
import recall_audit as ra  # noqa: E402
from common import wilson  # noqa: E402

DATES = ["2016-07-01", "2018-07-01", "2020-07-01", "2022-01-15", "2022-04-01", "2022-08-01"]
NO, YES, UNK = "no_explicit_disruption", "yes", "unknown"


def tiny(folder: Path, acute_model=(YES, YES, YES, YES), jan_feb_model=None, ledger_drop=0,
         extra_columns=False) -> Path:
    """Four cohort reports per period, three of them in the human reference.

    Default period, model labels  r1 yes, r2 yes, r3 no, r4 unknown
      model mean score            (1 + 1 + 0 + 0.5) / 4 = 0.625
      human labels                r1 no,  r3 yes, r4 yes   (r2 not in reference)
      residuals (human - score)   -1, +1, +0.5  -> mean 1/6
      corrected                   0.625 + 1/6 = 0.791667
    Acute period (Mar-Jun 2022), model labels all yes
      model mean 1; residuals -1, 0, 0 -> mean -1/3; corrected 2/3
    Reference cohorts: r1 and r3 are legacy378, r4 is new222.
    """
    prod, ref, key, ledger, frame = [], [], [], [], []
    for i, day in enumerate(DATES):
        model = [YES, YES, NO, UNK]
        if i == 4:
            model = list(acute_model)
        if i == 3 and jan_feb_model:
            model = list(jan_feb_model)
        for k in range(4):
            t = f"T{i}{k + 1}"
            prod.append(dict(ticket_id=t, event_date=f"{day} 09:00:00", continuity_disruption=model[k],
                             blockage_locus="vehicle_dispatch" if model[k] == YES else "not_applicable"))
            ledger.append(dict(ticket_id=t, current_frame_status="eligible_not_selected"))
        for k, human, cohort in [(1, NO, "legacy378"), (3, YES, "legacy378"), (4, YES, "new222")]:
            t = f"T{i}{k}"
            ref.append(dict(ticket_id=t, continuity_disruption=human,
                            blockage_locus="receiving_facility" if human == YES else "not_applicable"))
            key.append(dict(ticket_id=t, cohort=cohort))
        frame += [dict(ticket_id=f"T{i}2"), dict(ticket_id=f"T{i}4")]
    data = folder / "data"
    data.mkdir()
    ref_df = pd.DataFrame(ref)
    if extra_columns:
        ref_df["cohort"] = "ignored"
        ref_df["note"] = "ignored"
    pd.DataFrame(prod).to_csv(data / "production_labels.csv", index=False)
    ref_df.to_csv(data / "reference_labels.csv", index=False)
    pd.DataFrame(key).to_csv(data / "reference_key.csv", index=False)
    pd.DataFrame(frame).to_csv(data / "new_sampling_frame.csv", index=False)
    pd.DataFrame(ledger[ledger_drop:]).to_csv(data / "exposure_ledger.csv", index=False)
    cfg = {"files": {k: f"data/{k}.csv" for k in ["production_labels", "reference_labels", "reference_key",
                                                  "new_sampling_frame", "exposure_ledger"]},
           "recall_audit": {"identified_core": 100}, "output_dir": "out"}
    path = folder / "config.json"
    path.write_text(json.dumps(cfg))
    return path


def run(script: str, config: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, script, "--config", str(config), "--bootstrap", "50", *extra],
                          cwd=SCRIPTS, capture_output=True, text=True)


def primary(config: Path, table: str) -> pd.DataFrame:
    df = pd.read_csv(config.parent / "out" / "calibration" / f"{table}.csv")
    return df[(df.method == "ppi_pooled600") & (df.scenario == "reference_observed") & (df.model_surrogate == 0.5)]


def test_endpoint_coding():
    df = pd.DataFrame(dict(continuity_disruption=[YES, YES, YES, NO, UNK],
                           blockage_locus=["sending_facility", "unclear", "crew_or_in_transit",
                                           "not_applicable", "not_applicable"]))
    np.testing.assert_array_equal(cal.endpoint(df, "continuity_disruption", "identified"), [1, 1, 1, 0, np.nan])
    np.testing.assert_array_equal(cal.endpoint(df, "facility_interface", "identified"), [1, 0, 0, 0, np.nan])
    np.testing.assert_array_equal(cal.endpoint(df, "facility_interface", "latent"), [1, np.nan, 0, 0, np.nan])


def test_corrected_prevalence_and_contrast_by_hand():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        r = run("calibration.py", config)
        assert r.returncode == 0, r.stderr
        prev = primary(config, "corrected_prevalence").set_index(["endpoint", "period"])
        overall = prev.xs("continuity_disruption")
        assert math.isclose(overall.loc["baseline_2018_2019", "estimate"], 0.625 + 1 / 6)
        assert math.isclose(overall.loc["acute_stress_2022_03_06", "estimate"], 1 - 1 / 3)
        # Combined Jan 2020-Feb 2022: two periods of 4 reports each, equal weights.
        assert math.isclose(overall.loc["pandemic_2020_01_2022_02", "estimate"], 0.625 + 1 / 6)
        con = primary(config, "contrasts").set_index(["endpoint", "contrast"])
        assert math.isclose(con.loc[("continuity_disruption", "acute_vs_baseline"), "estimate"],
                            (1 - 1 / 3) - (0.625 + 1 / 6))
        # Facility: model never places a barrier at a facility (score 0, unknown 0.5);
        # human facility labels r3 = r4 = 1, r1 = 0 -> residuals 0, 1, 0.5 -> mean 0.5.
        facility = prev.xs("facility_interface")
        assert math.isclose(facility.loc["baseline_2018_2019", "estimate"], 0.5 / 4 + 0.5)
        # Single-cohort sensitivity reports only the references it uses.
        allrows = pd.read_csv(config.parent / "out" / "calibration" / "corrected_prevalence.csv")
        n = allrows[(allrows.period == "baseline_2018_2019") & (allrows.endpoint == "continuity_disruption")
                    & (allrows.model_surrogate == 0.5)].set_index("method").reference_n
        assert (n["ppi_pooled600"], n["ppi_legacy378"], n["ppi_new222"], n["model_auxiliary_mean"]) == (3, 2, 1, 0)


def test_minimal_estimator_matches_calibration():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        assert run("calibration.py", config).returncode == 0
        sys.argv = ["minimal_estimator.py", "--config", str(config), "--bootstrap", "50"]
        import minimal_estimator
        with contextlib.redirect_stdout(io.StringIO()):
            mini = minimal_estimator.main()
        mini = mini.set_index(["endpoint", "contrast"])
        # All 6 Table S5 contrasts for both endpoints must be present before comparing.
        s5 = {"acute_vs_baseline", "acute_vs_2020_2021", "acute_vs_intermediate", "recovery_vs_acute",
              "intermediate_vs_baseline", "recovery_vs_baseline"}
        expected = {(ep, c) for ep in ["continuity_disruption", "facility_interface"] for c in s5}
        assert set(mini.index) == expected, set(mini.index) ^ expected
        full = primary(config, "contrasts").set_index(["endpoint", "contrast"]).loc[mini.index]
        np.testing.assert_allclose(mini[["estimate", "ci_low", "ci_high"]].to_numpy(),
                                   full[["estimate", "ci_low", "ci_high"]].to_numpy(), rtol=0, atol=1e-12)


def test_extra_columns_are_ignored():
    with tempfile.TemporaryDirectory() as d:
        r = run("calibration.py", tiny(Path(d), extra_columns=True))
        assert r.returncode == 0, r.stderr


def test_all_unknown_period_does_not_crash():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d), jan_feb_model=(UNK, UNK, UNK, UNK))
        r = run("calibration.py", config)
        assert r.returncode == 0, r.stderr
        prev = primary(config, "corrected_prevalence").set_index(["endpoint", "period"])
        # Model mean 0.5; residuals -0.5, +0.5, +0.5 -> mean 1/6.
        assert math.isclose(prev.loc[("continuity_disruption", "y2022_jan_feb"), "estimate"], 0.5 + 1 / 6)


def test_incomplete_ledger_is_an_error():
    with tempfile.TemporaryDirectory() as d:
        r = run("out_of_domain_sensitivity.py", tiny(Path(d), ledger_drop=1))
        assert r.returncode != 0 and "exposure ledger lacks 1" in r.stderr


def test_recall_stratum_estimates_by_hand():
    full = pd.DataFrame(dict(audit_population_n=["10"] * 10, final_scope=["transport_core"] * 3 + ["uncertain"] * 7))
    assert ra.estimate(full, "transport_core") == (3.0, 0.0, 3)          # census: no variance
    part = pd.DataFrame(dict(audit_population_n=["100"] * 4, final_scope=["transport_core"] + ["uncertain"] * 3))
    total, var, k = ra.estimate(part, "transport_core")
    # N p = 100 x 1/4; N^2 (1 - n/N) s^2 / n = 10000 x 0.96 x 0.25 / 4
    assert (total, k) == (25.0, 1) and math.isclose(var, 600.0)


def test_recall_singleton_stratum_is_an_error():
    one = pd.DataFrame(dict(audit_population_n=["100"], final_scope=["transport_core"]))
    try:
        ra.estimate(one, "transport_core")
    except ValueError:
        return
    raise AssertionError("a partly sampled singleton stratum must not get zero variance")


def test_wilson():
    lo, hi = wilson(0, 10)
    assert lo == 0 and math.isclose(hi, 0.27754, abs_tol=1e-5)
    assert all(math.isnan(x) for x in wilson(0, 0))
    # Exact boundaries (k = 0 gave a tiny positive lower limit for n = 11 before).
    assert wilson(0, 11)[0] == 0.0 and wilson(11, 11)[1] == 1.0


def _edit(config: Path, name: str, fn) -> None:
    path = config.parent / "data" / f"{name}.csv"
    df = pd.read_csv(path, dtype=str)
    fn(df).to_csv(path, index=False)


def _fails(script: str, config: Path, message: str) -> None:
    r = run(script, config)
    assert r.returncode != 0 and message in r.stderr, r.stderr[-500:]


def test_invalid_inputs_rejected_by_every_entry_point():
    cases = [
        ("unknown human label", "reference_labels",
         lambda d: d.assign(continuity_disruption=d.continuity_disruption.where(d.index != 0, UNK)),
         "human-reference barrier status must be known"),
        ("blank model label", "production_labels",
         lambda d: d.assign(continuity_disruption=d.continuity_disruption.where(d.index != 0, None)),
         "blank continuity_disruption"),
        ("misspelled label", "production_labels",
         lambda d: d.assign(continuity_disruption=d.continuity_disruption.where(d.index != 0, "Yes")),
         "unexpected continuity_disruption"),
        ("duplicate reference id", "reference_labels", lambda d: pd.concat([d, d.iloc[[0]]]),
         "ticket_id must be present and unique"),
        ("one reference cohort missing", "reference_key", lambda d: d.assign(cohort="legacy378"),
         "cohorts must be exactly"),
    ]
    for label, name, fn, message in cases:
        for script in ["calibration.py", "out_of_domain_sensitivity.py", "minimal_estimator.py"]:
            with tempfile.TemporaryDirectory() as d:
                config = tiny(Path(d))
                _edit(config, name, fn)
                r = run(script, config)
                assert r.returncode != 0, (label, script)
                assert message in r.stderr or "reference_key must list" in r.stderr, (label, script, r.stderr[-300:])


def test_undefined_ledger_status_is_an_error():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        _edit(config, "exposure_ledger",
              lambda df: df.assign(current_frame_status=df.current_frame_status.where(df.index != 0, "eligble_not_selected")))
        _fails("out_of_domain_sensitivity.py", config, "undefined status")


def test_tipping_point_without_out_of_domain_reports_is_missing_not_infinite():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))      # every report is in domain
        r = run("out_of_domain_sensitivity.py", config)
        assert r.returncode == 0, r.stderr
        tip = pd.read_csv(config.parent / "out" / "out_of_domain_sensitivity" / "out_of_domain_tipping_point.csv")
        cols = [c for c in tip if c.startswith("tipping_delta_pp_")]
        assert not np.isinf(tip[cols].to_numpy(float)).any()


def test_recall_audit_population_must_be_consistent():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        audit = pd.DataFrame(dict(audit_stratum=["a"] * 3, audit_population_n=["10", "10", "12"],
                                  final_scope=["transport_core", "uncertain", "uncertain"]))
        audit.to_csv(config.parent / "data" / "recall_audit.csv", index=False)
        cfg = json.loads(config.read_text()); cfg["files"]["recall_audit"] = "data/recall_audit.csv"
        config.write_text(json.dumps(cfg))
        r = subprocess.run([sys.executable, "recall_audit.py", "--config", str(config)], cwd=SCRIPTS,
                           capture_output=True, text=True)
        assert r.returncode != 0 and "identical within each stratum" in r.stderr


def test_completecase_rr_matches_table_s5_formula():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        assert run("calibration.py", config).returncode == 0
        cc = pd.read_csv(config.parent / "out" / "calibration" / "model_completecase_contrasts.csv")
        row = cc[(cc.endpoint == "continuity_disruption") & (cc.contrast == "acute_vs_baseline")].iloc[0]
        # Acute: 4/4 known positive; baseline: 2/3 known positive (one unknown).
        assert math.isclose(row.rr, 1 / (2 / 3))
        se = math.sqrt((1 - 1) / 4 + (1 - 2 / 3) / 2)
        assert math.isclose(row.rr_ci_high, 1.5 * math.exp(1.96 * se))


def test_reference_bounds_point_is_midpoint_of_final_bounds():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        assert run("calibration.py", config, "--endpoint-mode", "latent").returncode == 0
        out = config.parent / "out" / "calibration_latent_sensitivity"
        for table in ["corrected_prevalence", "contrasts"]:
            df = pd.read_csv(out / f"{table}.csv")
            b = df[df.scenario == "reference_bounds"]
            assert len(b) and np.allclose(b.estimate, (b.bound_low + b.bound_high) / 2)
            assert b.ci_low_constrained.isna().all()


def test_rg_fit_reference_n_counts_each_fit_domain_once():
    with tempfile.TemporaryDirectory() as d:
        config = tiny(Path(d))
        assert run("calibration.py", config).returncode == 0
        df = pd.read_csv(config.parent / "out" / "calibration" / "corrected_prevalence.csv")
        rg = df[(df.method == "rogan_gladen_pooled600") & (df.endpoint == "continuity_disruption")
                & (df.model_surrogate == 0.5)].set_index("period")["rg_fit_reference_n"]
        # tiny() has 3 reference reports per period: 3 acute, 15 nonacute, 18 total.
        assert rg.loc["acute_stress_2022_03_06"] == 3
        assert rg.loc["baseline_2018_2019"] == 15
        assert rg.loc["pandemic_2020_01_2022_02"] == 15
        assert rg.loc["all_core"] == 18


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("ok", t.__name__)
    print(f"{len(tests)} tests passed")
