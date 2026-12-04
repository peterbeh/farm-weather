"""Farm + station configuration. Edit this file, not the code."""

# Approximate: Armenia, Sonsonate. elevation_m=475 is the Armenia reference elevation (1558 ft); replace with the
# surveyed elevation of the planting site once checked.
FARM = {"name": "Finca, Armenia (Sonsonate)", "lat": 13.745, "lon": -89.502, "elevation_m": 475}

# Station IDs are DISCOVERED at run time by matching `match` (accent/case-insensitive)
# against the names on SNET's parametros.php.  `id_hint` values come from an earlier
# ChatGPT conversation (the PDF) and were NOT independently verified; they are used
# only if name discovery fails, and a mismatch is logged.
# `elevation_m`: fill in if known (SNET does not publish it on that page). It enables
# a lapse-rate temperature correction to the farm elevation.
STATIONS = [
    {"key": "zapotitan", "label": "AgrC Zapotitán", "match": ["zapotitan"], "id_hint": 150, "elevation_m": 461.5},
    {"key": "san_julian", "label": "San Julián", "match": ["san julian"], "id_hint": 113, "elevation_m": 522.1},
    {"key": "izalco", "label": "Izalco", "match": ["izalco"], "id_hint": 111, "elevation_m": 440.1},
    {"key": "paso_del_oso", "label": "Paso del Oso", "match": ["paso del oso"], "id_hint": 143, "elevation_m": 310.0},
]
# Station colours follow the entity (validated categorical slots 1-4).
STATION_COLORS = {"zapotitan": "#257de0", "san_julian": "#f47230", "izalco": "#00b894", "paso_del_oso": "#f2a600"}
PRIMARY = "zapotitan"  # the only station expected to have temperature/humidity/solar/leaf wetness

SKIP_PARAMS = {"BA"}  # battery voltage: housekeeping
DEFAULT_PARAMS = ["AT", "RH", "DP", "SR", "SA", "DA", "RA", "PC", "PP", "SM", "ST", "LW", "BP", "HG"]

# Hours/day a reading satisfies a condition (stored as `aux`).
AUX_RULES = {"AT": (">=", 32.0), "RH": (">=", 90.0), "LW": (">=", 50.0)}  # LW threshold is an assumption

WIND_HEIGHT_M = 2.0  # anemometer height is not published by SNET; adjust if known
SNET_BASE = "https://www.snet.gob.sv/Geologia/pcbase2"
UTC_OFFSET_HOURS = -6  # El Salvador, no DST
