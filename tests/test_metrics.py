import math
from pathlib import Path

import pytest

import metrics
from metrics import haversine_km, heading_range, load_sessions, process_session, summarize

DATA_DIR = Path(__file__).resolve().parent.parent / "input" / "geojson"


def waypoint(second, lat=51.96, lon=7.62, speed=1.0, heading=90.0, accuracy=5.0, pan=0, zoom=0):
    return {
        "timestamp": f"2025-01-29T18:00:{second:02d}.000Z",
        "position": {"coords": {"latitude": lat, "longitude": lon, "speed": speed,
                                "heading": heading, "accuracy": accuracy, "altitude": 60}},
        "interaction": {"panCount": pan, "zoomCount": zoom, "rotation": 0},
        "taskNo": 1,
        "taskCategory": "nav",
    }


def test_haversine_one_degree_of_latitude():
    assert haversine_km(0, 0, 1, 0) == pytest.approx(111.195, abs=0.01)
    assert haversine_km(51.96, 7.62, 51.96, 7.62) == 0


@pytest.mark.parametrize(
    "heading, expected",
    [(0, "0 - 90"), (89.9, "0 - 90"), (90, "90 - 180"), (180, "180 - 270"),
     (270, "270 - 360"), (360, "270 - 360"), (None, None), (400, None)],
)
def test_heading_range(heading, expected):
    assert heading_range(heading) == expected


def test_interaction_counts_are_running_totals_not_summed():
    wps = [waypoint(i, pan=p, zoom=z) for i, (p, z) in enumerate([(0, 0), (0, 0), (3, 1), (5, 1.5), (5, 1.5)])]
    rows = process_session({"waypoints": wps}, "P")
    assert sum(r["panDelta"] for r in rows) == 5
    assert sum(r["zoomDelta"] for r in rows) == 1.5


def test_missing_speed_and_heading_become_none():
    rows = process_session({"waypoints": [waypoint(0, speed=-1, heading=-1)]}, "P")
    assert rows[0]["speed"] is None
    assert rows[0]["heading"] is None
    assert rows[0]["headingRange"] is None


def test_stop_needs_five_seconds_of_standing_still():
    # 0-5 s still (one stop), 6-7 s moving, 8-10 s still (too short), 11 s moving
    speeds = [0, 0, 0.1, 0, 0, 0, 1.2, 1.3, 0, 0, 0, 1.0]
    rows = process_session({"waypoints": [waypoint(i, speed=s) for i, s in enumerate(speeds)]}, "P")
    assert [r["stopStart"] for r in rows].count(1) == 1
    assert rows[0]["stopStart"] == 1
    assert rows[0]["stopDurationSec"] == 5


def test_invalid_speed_is_not_a_stop():
    rows = process_session({"waypoints": [waypoint(i, speed=-1) for i in range(10)]}, "P")
    assert sum(r["stopStart"] for r in rows) == 0


def test_inaccurate_fixes_are_left_out_of_route_length():
    wps = [
        waypoint(0, lat=51.9600),
        waypoint(1, lat=51.9700, accuracy=metrics.MAX_ACCURACY_M + 100),  # GPS jump
        waypoint(2, lat=51.9601),
    ]
    rows = process_session({"waypoints": wps}, "P")
    route = sum(r["segKm"] for r in rows)
    assert route == pytest.approx(haversine_km(51.96, 7.62, 51.9601, 7.62))


def test_records_are_sorted_and_durations_add_up():
    wps = [waypoint(s) for s in (4, 0, 2)]
    rows = process_session({"waypoints": wps}, "P")
    assert [r["timestamp"][-7:-5] for r in rows] == ["00", "02", "04"]
    assert sum(r["dtSec"] for r in rows) == 4


def test_waypoints_without_coordinates_are_skipped():
    bad = waypoint(1)
    bad["position"]["coords"]["latitude"] = None
    rows = process_session({"waypoints": [waypoint(0), bad]}, "P")
    assert len(rows) == 1


# ---- The study data in input/geojson -------------------------------------

@pytest.fixture(scope="module")
def summary():
    return {s["participant"]: s for s in summarize(load_sessions(DATA_DIR))}


def test_real_data_loads_three_groups(summary):
    assert sorted(summary) == ["Group-1", "Group-2", "Group-3"]
    assert summary["Group-1"]["records"] == 730
    assert summary["Group-2"]["records"] == 412
    assert summary["Group-3"]["records"] == 558


def test_real_data_interaction_counts_match_final_counter(summary):
    # The last waypoint's running totals: Group-1 panned 36 times and zoomed 19.5 steps.
    assert summary["Group-1"]["panCount"] == 36
    assert summary["Group-1"]["zoomCount"] == 19.5
    assert summary["Group-2"]["panCount"] == 0
    assert summary["Group-3"]["panCount"] == 22


def test_real_data_values_are_plausible_for_walking(summary):
    for s in summary.values():
        assert 0.3 < s["routeKm"] < 2
        assert 3 < s["avgSpeedKmh"] < 7
        assert s["stops"] < 20
        assert not math.isnan(s["durationMin"])
