"""CSV store: one row per (date, station, parameter). Diffs cleanly in git."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "daily.csv"
META_FILE = DATA_FILE.with_name("meta.json")
COLS = ["date", "station_key", "station_id", "param", "n", "mean", "min", "max", "sum", "last", "aux"]
KEY = ["date", "station_key", "param"]


def load(path: Path = DATA_FILE) -> pd.DataFrame:
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=COLS).astype({"date": "datetime64[ns]"})
    return pd.read_csv(path, parse_dates=["date"])


def upsert(new: pd.DataFrame, path: Path = DATA_FILE) -> pd.DataFrame:
    old = load(path)
    new = new.copy()
    new["date"] = pd.to_datetime(new["date"])
    both = pd.concat([old, new], ignore_index=True) if not old.empty else new
    both = both.drop_duplicates(KEY, keep="last").sort_values(KEY).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = both[COLS].copy()
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    out.round(3).to_csv(path, index=False)
    return both
