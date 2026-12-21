# Wayfinding Performance Dashboard

![Dashboard screenshot](https://github.com/user-attachments/assets/199eb313-0ccc-4ba5-b8a7-6d7ff848a948)

An interactive dashboard for analysing wayfinding performance from
GeoGami (location-based navigation app) sessions. A small Flask backend turns the raw
session logs into per-waypoint records, and the browser draws linked charts (D3, dc.js,
crossfilter) and a Leaflet map. Selecting a participant or dragging a time window on any chart
filters everything else, including the map layers and the summary table.

## What it shows

| Indicator | How it is calculated |
| --- | --- |
| Speed vs time | GPS speed (m/s) for each participant. Readings the phone marked as missing (`-1`) are left out. |
| Travel distance (km) | Sum of great-circle distances between consecutive GPS fixes. Fixes with a reported accuracy worse than 20 m are skipped, so GPS jumps don't inflate the route. |
| Travel time (min) | Time from the first to the last waypoint in the current selection. |
| Average speed (km/h) | Travel distance ÷ travel time. |
| Stops | Times the participant stood still (speed under 0.3 m/s) for at least 5 seconds. |
| Pan / zoom count | Map interactions during the session. GeoGami logs these as running totals, so the dashboard counts the increase between waypoints rather than adding the totals up. |

Map layers: a heatmap of positions, points coloured by compass heading
(0–90° north-east, 90–180° south-east, 180–270° south-west, 270–360° north-west) and clustered
stop locations.

The thresholds (`MAX_ACCURACY_M`, `STOP_SPEED_MS`, `MIN_STOP_S`) are at the top of
[`metrics.py`](metrics.py).

## Project structure

```
app.py               Flask app: serves the page, /data and /summary
metrics.py           Reads GeoGami logs and computes the per-waypoint fields
input/geojson/       One GeoGami session log per file (v1.json -> "Group-1", ...)
templates/index.html Dashboard page
public/static/       CSS, graphs.js and the bundled JavaScript libraries
tests/               pytest tests for the metrics and the endpoints
```

All JavaScript libraries are bundled in `public/static/lib`, so the dashboard needs no CDN:
D3 6.7, dc.js 4.2.7, crossfilter2 1.5.4, Leaflet 1.9.4, Leaflet.heat 0.2.0 and
Leaflet.markercluster 1.5.3. Only the map tiles (OpenStreetMap, Esri) load from the internet.

## Run it locally

Requires Python 3.9 or newer.

```bash
git clone https://github.com/Eric-Musoso/wayfinding_analysis.git
cd wayfinding_analysis
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000. Set `FLASK_DEBUG=1` to turn on Flask's debug mode while
developing, and `PORT` to use another port.

### API

- `GET /data` returns every waypoint record as JSON.
- `GET /summary` returns the per-participant indicators for the whole dataset.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Adding sessions

Export a session from GeoGami as JSON and put it in `input/geojson/`. Files named `v<N>.json`
are shown as `Group-<N>`; any other file is shown under its file name. The app reads every
`*.json` file in that folder at startup.

## Deploy to Vercel

Vercel detects the Flask app in `app.py` and serves `public/` from its CDN, so no `vercel.json`
is needed. Import the repository in Vercel (or run `vercel` from the project folder) and
deploy.

## License

[MIT](LICENSE)
