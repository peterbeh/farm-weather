"""Run with:  python -m unittest discover -s tests   (or pytest)"""
import unittest

import pandas as pd

from weather import agro
from weather.aggregate import aggregate_station_day, rain_from_counter
from weather.snet import parse_series, parse_station_index

INDEX_HTML = """<ul>
<li><a href="climatologia.php?estacionid=2">[2]</a> El Zapotillo El Zapotillo, <b>Lat 14.17530, Lon -89.41300</b></li>
<li>[HG] Nivel del río (m) <a href="tabla2.php?estacionid=2&amp;parametroid=HG&amp;fecha=2026-12-04">2026-12-04</a></li>
<li><a href="climatologia.php?estacionid=150">[150]</a> AgrC Zapotitán AgrC Zapotitán, <b>Lat 13.76820, Lon -89.41190</b></li>
<li>[AT] <a href="tabla2.php?estacionid=150&parametroid=AT&fecha=2026-12-04">x</a></li>
<li>[LW] <a href="tabla2.php?estacionid=150&parametroid=LW&fecha=2026-12-04">x</a></li></ul>"""

TABLE = """<table><tr><th>Dia</th><th>Hora</th><th>Medicion</th></tr>
<tr><td>Dec-03-2026</td><td>00:00</td><td>947.000</td></tr>
<tr><td>Dec-03-2026</td><td>00:32</td><td>947.500</td></tr>
<tr><td>Dec-03-2026</td><td>00:40</td><td>--</td></tr></table>"""


class T(unittest.TestCase):
    def test_index(self):
        idx = parse_station_index(INDEX_HTML)
        self.assertEqual(idx[2]["name"], "El Zapotillo")
        self.assertEqual(idx[2]["params"], ["HG"])
        self.assertEqual(idx[150]["name"], "AgrC Zapotitán")
        self.assertEqual(idx[150]["params"], ["AT", "LW"])
        self.assertAlmostEqual(idx[150]["lat"], 13.7682)

    def test_series(self):
        df = parse_series(TABLE)
        self.assertEqual(len(df), 2)
        self.assertEqual(df.value.iloc[1], 947.5)

    def test_rain_counter(self):
        df = pd.DataFrame({"value": [100, 100.4, 101.0, 0.2, 0.6, 400.0]})
        self.assertEqual(rain_from_counter(df), round(0.4 + 0.6 + 0.2 + 0.4, 2))  # reset counted, spike ignored
        self.assertEqual(rain_from_counter(df.iloc[:2], prev_last=99.0), 1.4)

    def test_aux_hours(self):
        ts = pd.date_range("2026-12-03", periods=6, freq="10min")
        rows = aggregate_station_day({"LW": pd.DataFrame({"ts": ts, "value": [0, 60, 80, 90, 10, 55]})})
        self.assertEqual(rows[0]["aux"], round(4 / 6, 2))

    def test_et0_realistic_dry_season_day(self):
        # San Miguel's real SR peak on 2026-12-03 was 5847.5 Wh/m2
        df = pd.DataFrame({"tmax": [33.0], "tmin": [20.0], "tmean": [26.0], "rh_mean": [60.0],
                           "rs_mj": [5847.5 * agro.WH_TO_MJ], "wind_ms": [1.5]}, index=pd.to_datetime(["2026-12-03"]))
        e = agro.et0(df)
        self.assertEqual(e.et0_method.iloc[0], "Penman-Monteith")
        self.assertTrue(3.0 < e.et0.iloc[0] < 6.5, e)
        e2 = agro.et0(df[["tmax", "tmin"]])
        self.assertEqual(e2.et0_method.iloc[0], "Hargreaves")

    def test_gdd_and_lapse(self):
        self.assertAlmostEqual(agro.gdd(pd.Series([33.0]), pd.Series([20.0])).iloc[0], 15.0)
        d = pd.DataFrame({"tmax": [30.0]})
        self.assertAlmostEqual(agro.adjust_temp_to_farm(d, 550.0, 350.0).tmax.iloc[0], 31.3)


if __name__ == "__main__":
    unittest.main()
