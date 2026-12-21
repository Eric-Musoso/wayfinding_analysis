"""Turn GeoGami session logs into per-waypoint records for the dashboard.

Each GeoGami log (``input/geojson/v*.json``) holds one navigation session: a
list of ``waypoints`` sampled about once per second, each with a GPS fix and
the map-interaction counters at that moment.

Two things about the raw data matter for the metrics:

* ``panCount``, ``zoomCount`` and ``rotation`` are running totals since the
  session started, so they must not be summed. Each record gets the increase
  since the previous record instead (``panDelta``, ``zoomDelta``), which can
  be summed over any time window.
* The phone reports ``-1`` for speed and heading when it has no valid
  reading. Those become ``None``.

Every per-record field the dashboard aggregates (``segKm``, ``dtSec``,
``stopStart``, ``panDelta``, ``zoomDelta``) is additive, so totals stay
correct when the dashboard filters by participant or by time window.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable

# GPS fixes less accurate than this (metres) are left out of the route length.
MAX_ACCURACY_M = 20.0
# Moving slower than this (m/s) counts as standing still.
STOP_SPEED_MS = 0.3
# Standing still for at least this long (seconds) counts as one stop.
MIN_STOP_S = 5.0

EARTH_RADIUS_KM = 6371.0088

HEADING_RANGES = ("0 - 90", "90 - 180", "180 - 270", "270 - 360")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 points, in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlmb = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def parse_time(value: str) -> datetime:
    """Parse an ISO-8601 timestamp such as ``2025-01-29T18:36:31.530Z``."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_reading(value) -> float | None:
    """Return a speed or heading, or ``None`` if the phone had no reading (-1)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if math.isnan(value) or value < 0:
        return None
    return float(value)


def heading_range(heading: float | None) -> str | None:
    """Bucket a compass heading (degrees clockwise from north) into quadrants."""
    if heading is None or heading > 360:
        return None
    if heading < 90:
        return HEADING_RANGES[0]
    if heading < 180:
        return HEADING_RANGES[1]
    if heading < 270:
        return HEADING_RANGES[2]
    return HEADING_RANGES[3]


def _counter(value, previous: float) -> float:
    """A running-total counter; a missing value means 'unchanged'."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return previous
    return float(value)


def process_session(data: dict, participant: str) -> list[dict]:
    """Convert one GeoGami session into a time-ordered list of records."""
    rows = []
    for wp in data.get("waypoints") or []:
        coords = (wp.get("position") or {}).get("coords") or {}
        lat, lon, ts = coords.get("latitude"), coords.get("longitude"), wp.get("timestamp")
        if lat is None or lon is None or not ts:
            continue
        interaction = wp.get("interaction") or {}
        speed = valid_reading(coords.get("speed"))
        heading = valid_reading(coords.get("heading"))
        rows.append(
            {
                "participant": participant,
                "timestamp": ts,
                "latitude": lat,
                "longitude": lon,
                "altitude": coords.get("altitude"),
                "accuracy": coords.get("accuracy"),
                "speed": speed,
                "heading": heading,
                "headingRange": heading_range(heading),
                "taskNo": wp.get("taskNo"),
                "taskCategory": wp.get("taskCategory"),
                "panCount": interaction.get("panCount"),
                "zoomCount": interaction.get("zoomCount"),
                "rotation": interaction.get("rotation"),
                "_t": parse_time(ts),
            }
        )

    rows.sort(key=lambda r: r["_t"])

    prev = None
    last_fix = None  # last point accurate enough to measure distance from
    pan = zoom = 0.0
    for r in rows:
        new_pan = _counter(r["panCount"], pan)
        new_zoom = _counter(r["zoomCount"], zoom)
        if prev is None:
            r["dtSec"] = 0.0
            r["panDelta"] = 0.0
            r["zoomDelta"] = 0.0
        else:
            r["dtSec"] = (r["_t"] - prev["_t"]).total_seconds()
            # max(0, ...) guards against a counter reset mid-session.
            r["panDelta"] = max(0.0, new_pan - pan)
            r["zoomDelta"] = max(0.0, new_zoom - zoom)
        pan, zoom = new_pan, new_zoom

        r["segKm"] = 0.0
        accuracy = r["accuracy"]
        if isinstance(accuracy, (int, float)) and accuracy <= MAX_ACCURACY_M:
            if last_fix is not None:
                r["segKm"] = haversine_km(
                    last_fix["latitude"], last_fix["longitude"], r["latitude"], r["longitude"]
                )
            last_fix = r
        prev = r

    _mark_stops(rows)

    for r in rows:
        r.pop("_t")
    return rows


def _mark_stops(rows: list[dict]) -> None:
    """Flag the first record of each stop: a run of standing still >= MIN_STOP_S."""
    for r in rows:
        r["stopStart"] = 0
        r["stopDurationSec"] = 0.0

    def still(r):
        return r["speed"] is not None and r["speed"] < STOP_SPEED_MS

    i, n = 0, len(rows)
    while i < n:
        if not still(rows[i]):
            i += 1
            continue
        j = i
        while j + 1 < n and still(rows[j + 1]):
            j += 1
        duration = (rows[j]["_t"] - rows[i]["_t"]).total_seconds()
        if duration >= MIN_STOP_S:
            rows[i]["stopStart"] = 1
            rows[i]["stopDurationSec"] = round(duration, 3)
        i = j + 1


def participant_name(path: Path) -> str:
    """``v1.json`` -> ``Group-1``; any other file name is used as it is."""
    match = re.fullmatch(r"v(\d+)", path.stem)
    return f"Group-{match.group(1)}" if match else path.stem


def load_sessions(data_dir: Path | str) -> list[dict]:
    """Load every ``*.json`` session in ``data_dir`` into one list of records."""
    records = []
    for path in sorted(Path(data_dir).glob("*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Skipping {path.name}: {exc}")
            continue
        rows = process_session(data, participant_name(path))
        if not rows:
            print(f"Skipping {path.name}: no waypoints with coordinates")
            continue
        records.extend(rows)
    return records


def summarize(records: Iterable[dict]) -> list[dict]:
    """Per-participant indicators, the same ones the dashboard table shows."""
    totals: dict[str, dict] = {}
    for r in records:
        t = totals.setdefault(
            r["participant"],
            {"participant": r["participant"], "records": 0, "routeKm": 0.0,
             "durationSec": 0.0, "stops": 0, "panCount": 0.0, "zoomCount": 0.0},
        )
        t["records"] += 1
        t["routeKm"] += r["segKm"]
        t["durationSec"] += r["dtSec"]
        t["stops"] += r["stopStart"]
        t["panCount"] += r["panDelta"]
        t["zoomCount"] += r["zoomDelta"]

    out = []
    for name in sorted(totals):
        t = totals[name]
        hours = t["durationSec"] / 3600
        out.append(
            {
                "participant": name,
                "records": t["records"],
                "routeKm": round(t["routeKm"], 3),
                "durationMin": round(t["durationSec"] / 60, 2),
                "avgSpeedKmh": round(t["routeKm"] / hours, 2) if hours else None,
                "stops": t["stops"],
                "panCount": t["panCount"],
                "zoomCount": t["zoomCount"],
            }
        )
    return out
