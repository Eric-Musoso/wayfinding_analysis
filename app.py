"""Wayfinding Performance Dashboard: Flask app.

Run locally with ``python app.py`` (or ``flask --app app run``) and open
http://127.0.0.1:5000. On Vercel this file is the entrypoint: Vercel finds the
Flask instance named ``app`` and serves ``public/`` from its CDN.
"""

import os
from pathlib import Path

from flask import Flask, jsonify, render_template

from metrics import load_sessions, summarize

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "input" / "geojson"

app = Flask(
    __name__,
    static_folder=str(BASE_DIR / "public" / "static"),
    static_url_path="/static",
    template_folder=str(BASE_DIR / "templates"),
)

# The logs are small and never change while the app runs, so load them once.
RECORDS = load_sessions(DATA_DIR)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/data")
def get_data():
    """Every waypoint record, with the per-record fields the charts sum."""
    if not RECORDS:
        return jsonify(error="No data available"), 500
    return jsonify(RECORDS)


@app.route("/summary")
def get_summary():
    """Per-participant indicators (unfiltered), handy for checking the dashboard."""
    if not RECORDS:
        return jsonify(error="No data available"), 500
    return jsonify(summarize(RECORDS))


if __name__ == "__main__":
    # Debug mode (with its interactive debugger) only when asked for: FLASK_DEBUG=1
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
