"""Farm weather + agronomy dashboard.   streamlit run app.py"""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from weather import agro, store
from weather.config import FARM, PRIMARY, STATIONS, STATION_COLORS

LABEL = {s["key"]: s["label"] for s in STATIONS}
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

st.set_page_config(page_title="Farm weather - Armenia, Sonsonate", layout="wide")


@st.cache_data(ttl=900)
def load():
    meta = json.loads(store.META_FILE.read_text()) if store.META_FILE.exists() else {}
    return store.load(), meta


def temp_axis(fig, *series):
    """Label the y-axis in both units: '28 °C (82 °F)'."""
    vals = pd.concat([pd.Series(x) for x in series]).dropna()
    if vals.empty:
        return fig
    lo, hi = float(vals.min()), float(vals.max())
    step = next(t for t in (1, 2, 5, 10, 20) if (hi - lo) / t <= 6)
    start = int(lo // step) * step
    ticks = [start + i * step for i in range(int((hi - start) // step) + 2)]
    fig.update_yaxes(tickvals=ticks, ticktext=[f"{t:.0f} °C ({agro.c2f(t):.0f} °F)" for t in ticks])
    return fig


def tline(fig, x, y, name, color, **kw):
    """Temperature line whose hover shows both units."""
    fig.add_scatter(x=x, y=y, name=name, line=dict(color=color, width=2), customdata=agro.c2f(y),
                    hovertemplate="%{y:.1f} °C (%{customdata:.1f} °F)", **kw)


def style(fig, title, ytitle, h=340):
    fig.update_layout(title=dict(text=title, font=dict(size=15, color=INK)), height=h, template="simple_white",
                      margin=dict(l=10, r=10, t=50, b=10), yaxis_title=ytitle, hovermode="x unified",
                      legend=dict(orientation="h", y=-0.2), font=dict(color=MUTED))
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    fig.update_xaxes(showgrid=False)
    return fig


daily, meta = load()
st.title("Farm weather & agronomy")
st.caption(f"{FARM['name']} · ~{FARM['elevation_m']} m · data: SNET / MARN El Salvador (preliminary, subject to verification)")

if daily.empty:
    st.warning("No data yet. Run `python -m weather.collector --days 7`, or enable the GitHub Action.")
    st.stop()

with st.sidebar:
    st.header("Settings")
    window = st.slider("Days to show", 7, 120, 30)
    st.subheader("Crop thresholds")
    base = st.number_input("GDD base temp (°C)", value=10.0)
    upper = st.number_input("GDD upper cut-off (°C)", value=30.0)
    heat = st.number_input("Heat-stress threshold (°C)", value=32.0)
    st.caption(f"= {agro.c2f(heat):.1f} °F")
    st.caption("Defaults are generic. Set them for the crop you plant.")

# -------- primary station (temperature, humidity, solar ...)
wp = agro.wide(daily, PRIMARY)
elev = next((s["elevation_m"] for s in STATIONS if s["key"] == PRIMARY), None)
wp_adj = agro.adjust_temp_to_farm(wp, elev) if not wp.empty else wp
if not wp.empty:
    wp_adj = wp_adj.join(agro.et0(wp_adj))
    wp_adj["gdd"] = agro.gdd(wp_adj["tmax"], wp_adj["tmin"], base, upper)
    complete = wp_adj[wp_adj["n_at"].fillna(0) >= 120]  # ~144 readings/day at 10 min
    cur = (complete if not complete.empty else wp_adj).iloc[-1]
    cur_date = (complete if not complete.empty else wp_adj).index[-1]
else:
    cur = pd.Series(dtype=float)
    cur_date = daily["date"].max()

EMPTY = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
rain = {k: agro.wide(daily, k).get("rain", EMPTY) for k in LABEL}
rain = {k: (v.dropna() if len(v) else EMPTY) for k, v in rain.items()}
rstat = agro.rain_stats(rain.get(PRIMARY, EMPTY))

# -------- headline
st.subheader(f"Latest complete day: {cur_date:%a %d %b %Y} · {LABEL[PRIMARY]}")
if wp.empty:
    st.error(f"{LABEL[PRIMARY]} returned no data. Check the Data status tab.")
else:
    f = lambda v, fmt: "n/a" if pd.isna(v) else format(v, fmt)  # noqa: E731
    c = st.columns(3)
    c[0].metric("Max temp", agro.fmt_temp(cur.get("tmax")))
    c[1].metric("Min temp", agro.fmt_temp(cur.get("tmin")))
    c[2].metric("Rain", f(cur.get("rain"), ".1f") + " mm")
    c = st.columns(3)
    c[0].metric("Humidity (mean)", f(cur.get("rh_mean"), ".0f") + " %")
    c[1].metric("ET₀", f(cur.get("et0"), ".1f") + " mm", help=f"Method: {cur.get('et0_method', 'n/a')}")
    c[2].metric("Soil moisture", f(cur.get("soil_moist"), ".0f") + " %")
    if elev is not None and FARM["elevation_m"] is not None:
        shift = agro.LAPSE_C_PER_M * (elev - FARM["elevation_m"])
        st.caption(f"Temperatures are shifted {agro.fmt_delta(shift)} from the station ({elev:.0f} m) to the farm ({FARM['elevation_m']:.0f} m) "
                   "using a standard 6.5 °C/km lapse rate. Local terrain can make the real difference larger or smaller.")
    if elev is None:
        st.caption("Temperatures are as measured at the station: station elevation is not set in `weather/config.py`, "
                   f"so no correction to the farm's {FARM['elevation_m']} m is applied (≈0.65 °C per 100 m).")

    al = agro.alerts(cur, rstat, heat_c=heat)
    if not al:
        st.success("No alerts from the generic rules.")
    for lvl, msg in al:
        (st.warning if lvl == "warn" else st.info)(msg)

tabs = st.tabs(["Rainfall", "Temperature & humidity", "Water balance", "Crop & disease", "Data status"])
since = daily["date"].max() - pd.Timedelta(days=window - 1)

# -------- rainfall: four stations
with tabs[0]:
    fig = go.Figure()
    for k, s in rain.items():
        if s.empty:
            continue
        s = s[pd.DatetimeIndex(s.index) >= since]
        if not s.empty:
            fig.add_bar(x=s.index, y=s.values, name=LABEL[k], marker_color=STATION_COLORS[k],
                        hovertemplate="%{y:.1f} mm")
    fig.update_layout(barmode="group", bargap=0.25)
    st.plotly_chart(style(fig, "Daily rainfall by station", "mm"), use_container_width=True)
    missing = [LABEL[k] for k, v in rain.items() if v.empty]
    if missing:
        st.warning("No rainfall data stored yet for: " + ", ".join(missing) + ". See the Data status tab.")
    rows = []
    for k, s in rain.items():
        r = agro.rain_stats(s) if len(s) else {}
        if r:
            rows.append({"Station": LABEL[k], "Last day (mm)": r["last_day"], "7 d (mm)": r["7d"],
                         "30 d (mm)": r["30d"], "Dry days": r["dry_days"], "Days of data": r["days_available"]})
    if rows:
        st.dataframe(pd.DataFrame(rows).round(1), hide_index=True, use_container_width=True)
        st.caption("7 d / 30 d totals are only complete once the archive covers that many days; check 'Days of data'. "
                   "Stations that disagree strongly are normal in the rainy season (convective storms are local).")

# -------- temperature & humidity
with tabs[1]:
    if wp.empty:
        st.info("No temperature data.")
    else:
        d = wp_adj[wp_adj.index >= since]
        fig = go.Figure()
        tline(fig, d.index, d["tmax"], "Max", "#f47230")
        tline(fig, d.index, d["tmin"], "Min", "#257de0", fill="tonexty", fillcolor="rgba(37,125,224,0.10)")
        fig.add_hline(y=heat, line_dash="dot", line_color=MUTED, annotation_text=f"heat stress {agro.fmt_temp(heat, 0)}")
        temp_axis(fig, d["tmax"], d["tmin"], pd.Series([heat]))
        st.plotly_chart(style(fig, f"{LABEL[PRIMARY]}: daily temperature range", ""), use_container_width=True)
        fig = go.Figure()
        fig.add_scatter(x=d.index, y=d["rh_mean"], name="Mean RH", line=dict(color="#257de0", width=2))
        fig.add_scatter(x=d.index, y=d["rh_min"], name="Min RH", line=dict(color="#00b894", width=2))
        st.plotly_chart(style(fig, f"{LABEL[PRIMARY]}: relative humidity", "%"), use_container_width=True)

# -------- water balance
with tabs[2]:
    if wp.empty or "et0" not in wp_adj:
        st.info("Needs temperature data from the primary station.")
    else:
        d = wp_adj[wp_adj.index >= since].copy()
        d["bal"] = (d["rain"].fillna(0) - d["et0"]).cumsum()
        fig = go.Figure()
        fig.add_bar(x=d.index, y=d["rain"], name="Rain", marker_color="#257de0")
        fig.add_scatter(x=d.index, y=d["et0"], name="ET₀", line=dict(color="#f47230", width=2))
        st.plotly_chart(style(fig, "Rain vs reference evapotranspiration", "mm/day"), use_container_width=True)
        fig = go.Figure()
        fig.add_scatter(x=d.index, y=d["bal"], name="Cumulative rain − ET₀", line=dict(color="#00b894", width=2))
        st.plotly_chart(style(fig, "Cumulative rain minus ET₀ over the window", "mm"), use_container_width=True)
        st.caption("ET₀ is the water demand of a reference grass surface, not your crop. Multiply by a crop coefficient "
                   "(Kc) for crop demand. Rain here is from the Zapotitán gauge only, and ignores runoff and irrigation.")

# -------- crop & disease
with tabs[3]:
    if wp.empty:
        st.info("No data.")
    else:
        d = wp_adj[wp_adj.index >= since]
        fig = go.Figure()
        fig.add_scatter(x=d.index, y=d["gdd"].cumsum(), name="Cumulative GDD", line=dict(color="#257de0", width=2))
        st.plotly_chart(style(fig, f"Growing degree days since {d.index.min():%d %b} (base {base:.0f} / cap {upper:.0f} °C)", "°C·day"),
                        use_container_width=True)
        a, b = st.columns(2)
        with a:
            fig = go.Figure()
            col = "leaf_wet_h" if d["leaf_wet_h"].notna().any() else "rh90_h"
            fig.add_bar(x=d.index, y=d[col], marker_color="#00b894", name="hours")
            st.plotly_chart(style(fig, "Hours leaf wetness" if col == "leaf_wet_h" else "Hours at RH ≥ 90 % (leaf-wetness proxy)", "h/day"),
                            use_container_width=True)
        with b:
            fig = go.Figure()
            fig.add_scatter(x=d.index, y=d["soil_moist"], name="Soil moisture", line=dict(color="#f2a600", width=2))
            st.plotly_chart(style(fig, "Soil moisture", "%"), use_container_width=True)
        st.caption("Soil moisture is a raw sensor % at an unknown depth/calibration: read it as a trend, not an absolute irrigation trigger.")

# -------- data status
with tabs[4]:
    st.write(f"Last collection (UTC): **{meta.get('updated_utc', 'unknown')}**")
    rows = []
    for s in meta.get("stations", []):
        sub = daily[daily.station_key == s["key"]]
        rows.append({"Station": s["label"], "SNET id": s["id"], "Matched by name": s["id_verified_by_name"],
                     "SNET name": s["snet_name"], "Lat": s["lat"], "Lon": s["lon"],
                     "Parameters": ", ".join(s["params"] or []), "Days stored": sub["date"].nunique(),
                     "Latest day": sub["date"].max().date() if not sub.empty else None})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.markdown("**Caveats.** SNET data are preliminary. SNET shows roughly the last 7 days only, so history builds up "
                "from the day the collector first ran. Stations other than Zapotitán may be rain-only.")
    with st.expander("Raw daily table"):
        st.dataframe(daily.sort_values(["date", "station_key", "param"], ascending=[False, True, True]), use_container_width=True)
