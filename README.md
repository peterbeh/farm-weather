# Farm weather & agronomy dashboard (SNET El Salvador)

Collects daily data from SNET's telemetric stations (AgrC Zapotitán, San Julián, Izalco, Paso del Oso),
stores it as `data/daily.csv`, and shows a Streamlit dashboard: latest-day summary, alerts, rainfall for all
four stations, temperature/humidity, rain vs ET₀, growing degree days, leaf wetness, soil moisture, data status.

## Set-up
1. Create a GitHub repo and push this folder. Settings → Actions → General → Workflow permissions → **Read and write**.
2. Actions tab → "Collect SNET data" → **Run workflow** once to seed data. It then runs daily at 13:00 UTC
   (= 07:00 El Salvador; GitHub can start it a few minutes late).
3. Deploy the dashboard free at share.streamlit.io: pick the repo, main file `app.py`. It reads `data/daily.csv`
   from the repo, so each daily commit updates it.
4. Local: `pip install -r requirements.txt && python -m weather.collector --days 7 && streamlit run app.py`

## Edit `weather/config.py`
- `FARM` lat/lon are approximate for Armenia town; use your surveyed point.
- Station `elevation_m` is empty (SNET doesn't list it on parametros.php). Fill it in to get a 6.5 °C/km correction to the farm's 350 m.
- Station IDs from the ChatGPT PDF (150, 113, 111, 143) were NOT verified. The collector looks stations up **by name** on SNET's index and logs a warning if the ID differs. Check the dashboard's "Data status" tab after the first run.

## Known limits
- SNET shows only about the last 7 days, so history accumulates from the first run (no backfill beyond that).
- Data are labelled preliminary by SNET. Units: wind in knots (converted), solar in Wh/m² (daily total = max of the running total).
- Rain-only stations (per the PDF) feed only the rainfall tab. All agronomy metrics come from Zapotitán.
- Alert thresholds, leaf-wetness cut-off (50 %), GDD base/cap and anemometer height are generic assumptions: tune for your crop.
- Tests: `python -m unittest discover -s tests`. The scraper was tested on fixtures only, not live HTML (see below).
