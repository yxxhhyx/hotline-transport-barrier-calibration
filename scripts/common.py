"""Shared helpers: configuration, analysis periods and Wilson intervals."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pandas as pd

# Six analysis periods. 2018-2019 is the reference baseline for all contrasts.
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
    return max(0.0, center - half), min(1.0, center + half)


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
