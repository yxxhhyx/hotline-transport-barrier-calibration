"""Shared helpers: configuration, analysis periods and Wilson intervals."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pandas as pd

# Six analysis periods. 2018-2019 is the primary reference baseline; each contrast
# names its own comparison period (see CONTRASTS in calibration.py).
# The study window is 1 June 2016 to 30 November 2022, so the first period
# ("2016-2017") starts on 2016-06-01; dates outside the window are "outside".
PERIOD_ORDER = [
    "pre_962120_2016_2017",
    "baseline_2018_2019",
    "pandemic_2020_2021",
    "y2022_jan_feb",
    "acute_stress_2022_03_06",
    "recovery_2022_07_11",
]


def classify_period(date: pd.Series) -> pd.Series:
    """Assign report dates to analysis periods; first and last days are inclusive."""
    date = pd.to_datetime(date, errors="coerce").dt.normalize()
    out = pd.Series("outside", index=date.index, dtype="object")
    out.loc[date.between("2016-06-01", "2017-12-31")] = "pre_962120_2016_2017"
    out.loc[date.between("2018-01-01", "2019-12-31")] = "baseline_2018_2019"
    out.loc[date.between("2020-01-01", "2021-12-31")] = "pandemic_2020_2021"
    out.loc[date.between("2022-01-01", "2022-02-28")] = "y2022_jan_feb"
    out.loc[date.between("2022-03-01", "2022-06-30")] = "acute_stress_2022_03_06"
    out.loc[date.between("2022-07-01", "2022-11-30")] = "recovery_2022_07_11"
    return out


def read_columns(path, required, optional=()) -> pd.DataFrame:
    """Read a CSV as strings, keeping only the named columns; extra columns are ignored."""
    wanted = set(required) | set(optional)
    df = pd.read_csv(path, dtype=str, usecols=lambda c: c in wanted)
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"{Path(path).name}: missing required column(s) {missing}")
    return df


def wilson(y: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return float("nan"), float("nan")
    p = y / n
    den = 1 + z * z / n
    center = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    # Exact limits at the boundaries (avoids tiny floating-point offsets).
    low = 0.0 if y == 0 else max(0.0, center - half)
    high = 1.0 if y == n else min(1.0, center + half)
    return low, high


CONTINUITY_VALUES = {"yes", "no_explicit_disruption", "unknown"}
LOCUS_VALUES = {"vehicle_dispatch", "crew_or_in_transit", "sending_facility", "receiving_facility",
                "community_or_policy", "unclear", "not_applicable"}
REFERENCE_COHORTS = {"legacy378", "new222"}


def check_labels(df: pd.DataFrame, name: str, human: bool = False) -> None:
    """Shared input checks for model (production) and human-reference labels.

    Values must follow prompt/schema_v3_6.json; blanks are errors. A barrier ("yes")
    needs a location and a non-barrier needs `not_applicable`. Human-reference labels
    must have a known barrier status, because both primary endpoints require it.
    """
    for col, allowed in [("continuity_disruption", CONTINUITY_VALUES), ("blockage_locus", LOCUS_VALUES)]:
        if df[col].isna().any():
            raise ValueError(f"{name}: blank {col} in {int(df[col].isna().sum())} row(s)")
        bad = sorted(set(df[col]) - allowed)
        if bad:
            raise ValueError(f"{name}: unexpected {col} value(s) {bad}")
    yes = df.continuity_disruption.eq("yes")
    if (yes & df.blockage_locus.eq("not_applicable")).any() or (~yes & ~df.blockage_locus.eq("not_applicable")).any():
        raise ValueError(f"{name}: blockage_locus must be a location exactly when continuity_disruption is 'yes'")
    if human and df.continuity_disruption.eq("unknown").any():
        raise ValueError(f"{name}: human-reference barrier status must be known for every report")


def check_unique(df: pd.DataFrame, name: str) -> None:
    if df.ticket_id.isna().any() or not df.ticket_id.is_unique:
        raise ValueError(f"{name}: ticket_id must be present and unique")


def load_config(path: str | Path) -> dict:
    """Read a JSON config; relative file paths are resolved against the config's folder."""
    path = Path(path).resolve()
    cfg = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    for key, value in list(cfg.get("files", {}).items()):
        if value:
            cfg["files"][key] = (base / value).resolve()
    cfg["output_dir"] = (base / cfg.get("output_dir", "outputs")).resolve()
    return cfg


def file_record(path: Path) -> dict:
    """Provenance entry without absolute paths: file name and SHA256 only."""
    return {"file": Path(path).name, "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()}
