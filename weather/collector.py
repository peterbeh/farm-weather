"""Collect daily data from SNET.

  python -m weather.collector                  # today + previous 2 days (El Salvador dates)
  python -m weather.collector --days 7         # SNET only lists about the last 7 days
  python -m weather.collector --start 2026-11-28 --end 2026-12-04
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from . import store
from .aggregate import aggregate_station_day
from .config import DEFAULT_PARAMS, SKIP_PARAMS, UTC_OFFSET_HOURS
from .snet import discover_stations, fetch_series

log = logging.getLogger("collector")


def today_sv() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=UTC_OFFSET_HOURS)).date()


def collect(days: list[date], pause: float = 0.3) -> None:
    stations = discover_stations()
    existing = store.load()
    out, report = [], []
    for st in stations:
        params = [p for p in (st["params"] or DEFAULT_PARAMS) if p not in SKIP_PARAMS]
        log.info("%s (id %s): %s", st["label"], st["id"], ",".join(params))
        for d in days:
            series = {}
            for p in params:
                try:
                    series[p] = fetch_series(st["id"], p, d)
                except Exception as e:  # noqa: BLE001
                    log.warning("  %s %s %s failed: %s", st["key"], p, d, e)
                time.sleep(pause)
            prev_pc = None
            if not existing.empty:
                m = existing[(existing.station_key == st["key"]) & (existing.param == "PC")
                             & (existing.date == pd.Timestamp(d - timedelta(days=1)))]
                if not m.empty:
                    prev_pc = float(m["last"].iloc[-1])
            for r in aggregate_station_day(series, prev_pc):
                out.append({"date": d.isoformat(), "station_key": st["key"], "station_id": st["id"], **r})
            got = sum(1 for s in series.values() if not s.empty)
            log.info("  %s: %d/%d params with data", d, got, len(params))
        report.append({"key": st["key"], "label": st["label"], "id": st["id"], "snet_name": st["snet_name"],
                       "lat": st["lat"], "lon": st["lon"], "params": st["params"],
                       "id_verified_by_name": st["snet_name"] is not None})
    if out:
        store.upsert(pd.DataFrame(out))
    store.META_FILE.write_text(json.dumps(
        {"updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stations": report}, indent=1))
    if not out:
        raise SystemExit("Nothing collected - SNET unreachable or layout changed.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    end = date.fromisoformat(a.end) if a.end else today_sv()
    start = date.fromisoformat(a.start) if a.start else end - timedelta(days=a.days - 1)
    collect([start + timedelta(days=i) for i in range((end - start).days + 1)])


if __name__ == "__main__":
    main()
