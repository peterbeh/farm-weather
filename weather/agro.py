"""Agricultural metrics from daily station data."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .config import FARM, WIND_HEIGHT_M

KN_TO_MS = 0.514444
WH_TO_MJ = 0.0036
LAPSE_C_PER_M = 0.0065


def c2f(c: float) -> float:
    return c * 9 / 5 + 32


def fmt_temp(c, digits: int = 1) -> str:
    """'33.9 °C (93.0 °F)'; 'n/a' for missing values."""
    return "n/a" if c is None or pd.isna(c) else f"{c:.{digits}f} °C ({c2f(c):.{digits}f} °F)"


def fmt_delta(dc: float) -> str:
    """A temperature DIFFERENCE: scales by 1.8 but has no +32 offset."""
    return f"{dc:+.2f} °C ({dc * 1.8:+.2f} °F)"


def wide(daily: pd.DataFrame, station_key: str) -> pd.DataFrame:
    """One row per date, friendly columns, for one station."""
    d = daily[daily.station_key == station_key]
    if d.empty:
        return pd.DataFrame()

    def col(param, stat):
        s = d[d.param == param].drop_duplicates("date", keep="last").set_index("date")[stat]
        return s

    out = pd.DataFrame({
        "tmean": col("AT", "mean"), "tmax": col("AT", "max"), "tmin": col("AT", "min"),
        "rh_mean": col("RH", "mean"), "rh_min": col("RH", "min"),
        "dewpoint": col("DP", "mean"), "rain": col("RAIN", "sum"),
        "rs_mj": col("SR", "max") * WH_TO_MJ,  # SR is a running Wh/m2 total that resets in the evening
        "wind_ms": col("SA", "mean") * KN_TO_MS, "gust_ms": col("RA", "max") * KN_TO_MS,
        "soil_moist": col("SM", "mean"), "soil_temp": col("ST", "mean"),
        "leaf_wet_h": col("LW", "aux"), "rh90_h": col("RH", "aux"), "heat_h": col("AT", "aux"),
        "n_at": col("AT", "n"),
    })
    return out.sort_index().dropna(how="all")


def adjust_temp_to_farm(df: pd.DataFrame, station_elev_m: float | None, farm_elev_m: float | None = FARM["elevation_m"]) -> pd.DataFrame:
    """Shift temperatures with a 6.5 C/km lapse rate. No-op unless the station elevation is known."""
    if station_elev_m is None or farm_elev_m is None:
        return df
    shift = LAPSE_C_PER_M * (station_elev_m - farm_elev_m)
    df = df.copy()
    for c in ("tmean", "tmax", "tmin", "dewpoint"):
        if c in df:
            df[c] = df[c] + shift
    return df


def gdd(tmax: pd.Series, tmin: pd.Series, base: float = 10.0, upper: float = 30.0) -> pd.Series:
    """Growing degree days, modified method (temps clamped to [base, upper])."""
    hi = tmax.clip(lower=base, upper=upper)
    lo = tmin.clip(lower=base, upper=upper)
    return (hi + lo) / 2 - base


def _e0(t):
    return 0.6108 * np.exp(17.27 * t / (t + 237.3))


def _ra(lat_deg: float, doy) -> np.ndarray:
    """Extraterrestrial radiation, MJ/m2/day (FAO-56 eq. 21)."""
    phi = math.radians(lat_deg)
    doy = np.asarray(doy, dtype=float)
    dr = 1 + 0.033 * np.cos(2 * np.pi * doy / 365)
    dec = 0.409 * np.sin(2 * np.pi * doy / 365 - 1.39)
    ws = np.arccos(np.clip(-math.tan(phi) * np.tan(dec), -1, 1))
    return 24 * 60 / np.pi * 0.0820 * dr * (ws * np.sin(phi) * np.sin(dec) + np.cos(phi) * np.cos(dec) * np.sin(ws))


def et0(df: pd.DataFrame, lat: float = FARM["lat"], z: float = FARM["elevation_m"]) -> pd.DataFrame:
    """Reference ET (mm/day). FAO-56 Penman-Monteith when radiation, humidity and wind exist; else Hargreaves."""
    idx = pd.DatetimeIndex(df.index)
    ra = pd.Series(_ra(lat, idx.dayofyear), index=df.index)
    nan = pd.Series(np.nan, index=df.index)
    tmax, tmin = df.get("tmax", nan), df.get("tmin", nan)
    tmean = df.get("tmean", nan).fillna((tmax + tmin) / 2)
    harg = 0.0023 * (tmean + 17.8) * np.sqrt((tmax - tmin).clip(lower=0)) * ra * 0.408

    rs, rh, uz = df.get("rs_mj", nan), df.get("rh_mean", nan), df.get("wind_ms", nan)
    u2 = uz * 4.87 / math.log(67.8 * WIND_HEIGHT_M - 5.42)
    P = 101.3 * ((293 - 0.0065 * z) / 293) ** 5.26
    gamma = 0.000665 * P
    delta = 4098 * _e0(tmean) / (tmean + 237.3) ** 2
    es = (_e0(tmax) + _e0(tmin)) / 2
    ea = rh / 100 * es
    rso = (0.75 + 2e-5 * z) * ra
    rnl = 4.903e-9 * (((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2) * (0.34 - 0.14 * np.sqrt(ea)) \
        * (1.35 * (rs / rso).clip(0.3, 1.0) - 0.35)
    rn = 0.77 * rs - rnl
    pm = (0.408 * delta * rn + gamma * 900 / (tmean + 273) * u2 * (es - ea)) / (delta + gamma * (1 + 0.34 * u2))
    ok = rs.between(1, 35) & pm.notna()
    et = pm.where(ok, harg).clip(lower=0)
    method = pd.Series(np.where(ok, "Penman-Monteith", np.where(harg.notna(), "Hargreaves", "")), index=df.index)
    return pd.DataFrame({"et0": et, "et0_method": method})


def rain_stats(rain: pd.Series) -> dict:
    r = rain.dropna().sort_index()
    if r.empty:
        return {}
    last = r.index.max()
    win = lambda n: float(r[r.index > last - pd.Timedelta(days=n)].sum())  # noqa: E731
    dry = 0
    for v in r.iloc[::-1]:
        if v < 1.0:
            dry += 1
        else:
            break
    return {"last_date": last, "last_day": float(r.iloc[-1]), "7d": win(7), "30d": win(30), "dry_days": dry,
            "days_available": len(r)}


def alerts(row: pd.Series, rain: dict, heat_c=32.0, heavy_mm=50.0, dry_days=7) -> list[tuple[str, str]]:
    """(level, message). Generic heuristics - tune thresholds for the crop."""
    out = []
    g = lambda k: row.get(k) if row is not None and pd.notna(row.get(k)) else None  # noqa: E731
    if g("tmax") is not None and g("tmax") >= heat_c:
        out.append(("warn", f"Heat stress risk: max {fmt_temp(g('tmax'))} (threshold {fmt_temp(heat_c, 0)})"))
    tm = g("tmean")
    if g("leaf_wet_h") is not None and g("leaf_wet_h") >= 8 and tm is not None and 18 <= tm <= 28:
        out.append(("warn", f"Fungal pressure: {g('leaf_wet_h'):.0f} h leaf wetness at {fmt_temp(tm)} mean"))
    elif g("rh90_h") is not None and g("rh90_h") >= 12 and tm is not None and 18 <= tm <= 28:
        out.append(("info", f"Humid conditions: {g('rh90_h'):.0f} h at RH ≥ 90 % (proxy for disease pressure)"))
    if rain and rain.get("last_day", 0) >= heavy_mm:
        out.append(("warn", f"Heavy rain: {rain['last_day']:.0f} mm in one day (erosion / waterlogging risk)"))
    if rain and rain.get("dry_days", 0) >= dry_days:
        out.append(("info", f"Dry spell: {rain['dry_days']} consecutive days under 1 mm"))
    return out
