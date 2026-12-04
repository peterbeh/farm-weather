"""Scraper for SNET / MARN El Salvador telemetric stations."""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from datetime import date, datetime

import pandas as pd
import requests
from bs4 import BeautifulSoup

from .config import SNET_BASE, STATIONS

log = logging.getLogger("snet")
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_session = requests.Session()
_session.headers["User-Agent"] = "farm-weather-dashboard/1.0 (personal agricultural monitoring)"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


def _get(url: str, retries: int = 3, **params) -> str:
    last = None
    for i in range(retries):
        try:
            r = _session.get(url, params=params or None, timeout=30)
            r.raise_for_status()
            # Pages are not UTF-8 (the title came back with replacement chars); try utf-8, else latin-1.
            try:
                return r.content.decode("utf-8")
            except UnicodeDecodeError:
                return r.content.decode("latin-1")
        except requests.RequestException as e:
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"GET failed for {url}: {last}")


def _dedupe_words(name: str) -> str:
    """The index prints each station name twice ('El Zapotillo El Zapotillo')."""
    w = name.split()
    h = len(w) // 2
    return " ".join(w[:h]) if len(w) % 2 == 0 and w[:h] == w[h:] else name


def parse_station_index(html: str) -> dict[int, dict]:
    """parametros.php -> {station_id: {name, lat, lon, params}}."""
    out: dict[int, dict] = {}
    parts = re.split(r"(?=<a[^>]*climatologia\.php\?estacionid=\d+)", html)
    for part in parts[1:]:
        sid = int(re.search(r"climatologia\.php\?estacionid=(\d+)", part).group(1))
        text = BeautifulSoup(part, "html.parser").get_text(" ", strip=True)
        m = re.search(r"^\W*\d*\W*(.+?),\s*Lat\s*(-?\d+\.?\d*)\s*,?\s*Lon\s*(-?\d+\.?\d*)", text)
        name = lat = lon = None
        if m:
            name = _dedupe_words(re.sub(r"\s+", " ", m.group(1)).strip())
            lat, lon = float(m.group(2)), float(m.group(3))
        codes = sorted(set(re.findall(rf"estacionid={sid}&(?:amp;)?parametroid=([A-Z0-9]{{2}})", part)))
        out[sid] = {"name": name, "lat": lat, "lon": lon, "params": codes}
    return out


def discover_stations() -> list[dict]:
    index = {}
    try:
        index = parse_station_index(_get(f"{SNET_BASE}/parametros.php"))
        log.info("SNET index: %d stations", len(index))
    except Exception as e:  # noqa: BLE001
        log.warning("Could not load station index (%s); falling back to id_hint", e)
    resolved = []
    for st in STATIONS:
        hit = next(((sid, i) for sid, i in index.items() if any(k in norm(i["name"]) for k in st["match"])), None)
        if hit:
            sid, info = hit
            if st["id_hint"] != sid:
                log.warning("%s: discovered ID %s != id_hint %s; using discovered", st["label"], sid, st["id_hint"])
            resolved.append({**st, "id": sid, "snet_name": info["name"], "lat": info["lat"], "lon": info["lon"], "params": info["params"]})
        else:
            log.warning("%s: not found by name; using UNVERIFIED id_hint %s", st["label"], st["id_hint"])
            resolved.append({**st, "id": st["id_hint"], "snet_name": None, "lat": None, "lon": None, "params": None})
    return resolved


def parse_series(html: str) -> pd.DataFrame:
    """tabla2.php page -> DataFrame[ts, value] in local (El Salvador) time."""
    rows = []
    for tr in BeautifulSoup(html, "html.parser").find_all("tr"):
        tds = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(tds) < 3:
            continue
        m = re.fullmatch(r"([A-Za-z]{3})-(\d{2})-(\d{4})", tds[0])
        t = re.fullmatch(r"(\d{1,2}):(\d{2})", tds[1])
        if not (m and t) or m.group(1).lower() not in MONTHS:
            continue
        try:
            v = float(tds[2].replace(",", ""))
        except ValueError:
            continue
        rows.append((datetime(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)), int(t.group(1)), int(t.group(2))), v))
    return pd.DataFrame(rows, columns=["ts", "value"]).sort_values("ts").reset_index(drop=True)


def fetch_series(station_id: int, param: str, day: date) -> pd.DataFrame:
    return parse_series(_get(f"{SNET_BASE}/tabla2.php", estacionid=station_id, parametroid=param, fecha=day.isoformat()))
