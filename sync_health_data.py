#!/usr/bin/env python3
"""
Parses Health Connect export (SQLite database inside a zip) into fitness_data.json.

Usage:
    python sync_health_data.py --local ~/Downloads/"Health Connect.zip"
"""

import argparse
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

OUTPUT_FILE = Path(__file__).parent / "fitness_data.json"
IST = timezone(timedelta(hours=5, minutes=30))


def epoch_ms_to_iso(ms, zone_offset_sec=19800):
    """Convert epoch milliseconds + zone offset to ISO string."""
    tz = timezone(timedelta(seconds=zone_offset_sec))
    return datetime.fromtimestamp(ms / 1000, tz=tz).isoformat()


def parse_db(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    records = {
        "steps": [], "heart_rate": [], "sleep": [], "spo2": [],
        "hrv": [], "calories": [], "distance": [],
        "skin_temperature": [], "stress": [],
        "metadata": {"exported_at": datetime.now(timezone.utc).isoformat(), "source": "health_connect"}
    }

    # Steps
    cur.execute("SELECT start_time, start_zone_offset, end_time, count FROM steps_record_table")
    for r in cur:
        records["steps"].append({
            "time": epoch_ms_to_iso(r["start_time"], r["start_zone_offset"]),
            "end_time": epoch_ms_to_iso(r["end_time"], r["start_zone_offset"]),
            "value": r["count"]
        })

    # Heart rate (series table has the actual BPM readings)
    cur.execute("""
        SELECT s.beats_per_minute, s.epoch_millis, t.start_zone_offset
        FROM heart_rate_record_series_table s
        JOIN heart_rate_record_table t ON s.parent_key = t.row_id
    """)
    for r in cur:
        records["heart_rate"].append({
            "time": epoch_ms_to_iso(r["epoch_millis"], r["start_zone_offset"]),
            "value": r["beats_per_minute"]
        })

    # Resting heart rate
    cur.execute("SELECT time, zone_offset, beats_per_minute FROM resting_heart_rate_record_table")
    for r in cur:
        records["heart_rate"].append({
            "time": epoch_ms_to_iso(r["time"], r["zone_offset"]),
            "value": r["beats_per_minute"],
            "type": "resting"
        })

    # Sleep: HART writes 1-min stage entries as separate session rows.
    # Group consecutive entries (gap < 30 min) into actual sleep sessions.
    cur.execute("""
        SELECT s.row_id, s.start_time, s.start_zone_offset, s.end_time,
               st.stage_type
        FROM sleep_session_record_table s
        LEFT JOIN sleep_stages_table st ON st.parent_key = s.row_id
        ORDER BY s.start_time
    """)
    stage_map = {0: "unknown", 1: "awake", 2: "sleeping", 3: "out_of_bed", 4: "light", 5: "deep", 6: "rem"}
    raw_stages = []
    for r in cur:
        raw_stages.append({
            "start_ms": r["start_time"], "end_ms": r["end_time"],
            "zo": r["start_zone_offset"],
            "stage": stage_map.get(r["stage_type"], "unknown") if r["stage_type"] is not None else "sleeping"
        })

    # Group into sessions: new session if gap > 30 min
    GAP_MS = 30 * 60 * 1000
    sessions = []
    current = []
    for s in raw_stages:
        if current and (s["start_ms"] - current[-1]["end_ms"]) > GAP_MS:
            sessions.append(current)
            current = []
        current.append(s)
    if current:
        sessions.append(current)

    for session_stages in sessions:
        zo = session_stages[0]["zo"]
        start_ms = session_stages[0]["start_ms"]
        end_ms = session_stages[-1]["end_ms"]
        duration_min = (end_ms - start_ms) / 60000

        # Aggregate stage durations
        stage_summary = {}
        for s in session_stages:
            dur = (s["end_ms"] - s["start_ms"]) / 60000
            stage_summary[s["stage"]] = stage_summary.get(s["stage"], 0) + dur

        records["sleep"].append({
            "start_time": epoch_ms_to_iso(start_ms, zo),
            "end_time": epoch_ms_to_iso(end_ms, zo),
            "duration_minutes": round(duration_min, 1),
            "stages": {k: round(v, 1) for k, v in stage_summary.items()}
        })

    # SpO2
    cur.execute("SELECT time, zone_offset, percentage FROM oxygen_saturation_record_table")
    for r in cur:
        records["spo2"].append({"time": epoch_ms_to_iso(r["time"], r["zone_offset"]), "value": r["percentage"]})

    # HRV
    cur.execute("SELECT time, zone_offset, heart_rate_variability_millis FROM heart_rate_variability_rmssd_record_table")
    for r in cur:
        records["hrv"].append({"time": epoch_ms_to_iso(r["time"], r["zone_offset"]), "value": r["heart_rate_variability_millis"]})

    # Calories
    cur.execute("SELECT start_time, start_zone_offset, end_time, energy FROM total_calories_burned_record_table")
    for r in cur:
        records["calories"].append({
            "time": epoch_ms_to_iso(r["start_time"], r["start_zone_offset"]),
            "end_time": epoch_ms_to_iso(r["end_time"], r["start_zone_offset"]),
            "value": r["energy"]
        })

    # Distance
    cur.execute("SELECT start_time, start_zone_offset, end_time, distance FROM distance_record_table")
    for r in cur:
        records["distance"].append({
            "time": epoch_ms_to_iso(r["start_time"], r["start_zone_offset"]),
            "end_time": epoch_ms_to_iso(r["end_time"], r["start_zone_offset"]),
            "value_meters": r["distance"]
        })

    # Skin temperature
    cur.execute("SELECT start_time, start_zone_offset, baseline FROM skin_temperature_record_table")
    for r in cur:
        records["skin_temperature"].append({
            "time": epoch_ms_to_iso(r["start_time"], r["start_zone_offset"]),
            "value_celsius": r["baseline"]
        })

    conn.close()

    # Sort all by time
    for key in records:
        if isinstance(records[key], list) and records[key]:
            records[key].sort(key=lambda r: r.get("time", r.get("start_time", "")))

    return records


def main():
    parser = argparse.ArgumentParser(description="Parse Health Connect export")
    parser.add_argument("--local", required=True, help="Path to Health Connect.zip")
    parser.add_argument("--output", default=str(OUTPUT_FILE))
    args = parser.parse_args()

    # Extract SQLite DB from zip
    with zipfile.ZipFile(args.local) as zf:
        db_name = [n for n in zf.namelist() if n.endswith(".db")][0]
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            tmp.write(zf.read(db_name))
            tmp_path = tmp.name

    print(f"Parsing {db_name}...")
    records = parse_db(tmp_path)
    Path(tmp_path).unlink()

    Path(args.output).write_text(json.dumps(records, indent=2))
    counts = {k: len(v) for k, v in records.items() if isinstance(v, list)}
    print(f"Saved to {args.output}")
    print(f"Records: {json.dumps(counts)}")


if __name__ == "__main__":
    main()
