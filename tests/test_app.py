from app import app


def client():
    app.config.update(TESTING=True)
    return app.test_client()


def test_dashboard_page_loads_its_scripts():
    res = client().get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    for script in ("d3.min.js", "crossfilter.min.js", "dc.min.js", "leaflet.js", "js/graphs.js"):
        assert script in html


def test_data_endpoint_returns_all_records():
    res = client().get("/data")
    assert res.status_code == 200
    rows = res.get_json()
    assert len(rows) == 730 + 412 + 558
    first = rows[0]
    for key in ("participant", "timestamp", "latitude", "longitude", "speed", "heading",
                "headingRange", "segKm", "dtSec", "stopStart", "panDelta", "zoomDelta"):
        assert key in first


def test_summary_endpoint():
    res = client().get("/summary")
    assert res.status_code == 200
    assert [s["participant"] for s in res.get_json()] == ["Group-1", "Group-2", "Group-3"]


def test_static_files_are_served():
    res = client().get("/static/js/graphs.js")
    assert res.status_code == 200
