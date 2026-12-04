"""10-minute readings -> one row per (day, station, parameter)."""
from __future__ import annotations

import operator

import pandas as pd

from .config import AUX_RULES

_OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt}
MAX_STEP_MM = 50.0  # a single reading-to-reading jump above this is treated as a sensor glitch


def rain_from_counter(df: pd.DataFrame, prev_last: float | None = None) -> float:
    """Daily rain (mm) from a cumulative counter; tolerates resets and spikes."""
    if df.empty:
        return float("nan")
    vals = df["value"].tolist()
    if prev_last is not None and not pd.isna(prev_last):
        vals = [prev_last] + vals
    total = 0.0
    for a, b in zip(vals, vals[1:]):
        d = b - a
        if d < 0:  # counter reset: value after reset is rain since reset
            d = b if b <= MAX_STEP_MM else 0.0
        if d <= MAX_STEP_MM:
            total += d
    return round(total, 2)


def aggregate_station_day(series: dict[str, pd.DataFrame], prev_pc_last: float | None = None) -> list[dict]:
    rows = []
    for code, df in series.items():
        if df is None or df.empty:
            continue
        v = df["value"]
        aux = None
        if code in AUX_RULES:
            op, thr = AUX_RULES[code]
            step_h = (df["ts"].diff().dt.total_seconds().median() or 600) / 3600 if len(df) > 1 else 10 / 60
            aux = round(float(_OPS[op](v, thr).sum()) * step_h, 2)
        rows.append(dict(param=code, n=int(len(v)), mean=float(v.mean()), min=float(v.min()), max=float(v.max()),
                         sum=float(v.sum()), last=float(v.iloc[-1]), aux=aux))
    pc, pp = series.get("PC"), series.get("PP")
    if pc is not None and not pc.empty:
        rain = rain_from_counter(pc, prev_pc_last)
    elif pp is not None and not pp.empty:
        rain = round(float(pp["value"].clip(lower=0).sum()), 2)  # ASSUMES PP is mm per reading
    else:
        rain = None
    if rain is not None:
        rows.append(dict(param="RAIN", n=1, mean=rain, min=rain, max=rain, sum=rain, last=rain, aux=None))
    return rows
