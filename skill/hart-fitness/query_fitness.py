#!/usr/bin/env python3
"""Query parsed HART fitness data for the OpenClaw skill."""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA_FILE = Path.home() / "hart-fitness-agent" / "fitness_data.json"


def load_data():
    if not DATA_FILE.exists():
        print(f"No fitness data found at {DATA_FILE}. Run sync_health_data.py first.")
        sys.exit(1)
    return json.loads(DATA_FILE.read_text())


def filter_by_days(records, days):
    """Filter records to the last N days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    cutoff_str = cutoff.isoformat()
    return [r for r in records if r.get("time", r.get("start_time", "")) >= cutoff_str]


def summarize_metric(records, metric):
    """Generate a summary for a specific metric."""
    if not records:
        return f"No {metric} data available for this period."

    if metric == "steps":
        total = sum(r.get("value", 0) for r in records)
        daily = {}
        for r in records:
            day = r.get("time", "")[:10]
            daily[day] = daily.get(day, 0) + int(r.get("value", 0))
        avg = total // max(len(daily), 1)
        lines = [f"Total steps: {total:,}", f"Daily average: {avg:,}"]
        for day, count in sorted(daily.items()):
            lines.append(f"  {day}: {count:,} steps")
        return "\n".join(lines)

    elif metric == "heart_rate":
        vals = [r["value"] for r in records if r.get("value")]
        if not vals:
            return "No heart rate data."
        return f"Heart rate — Avg: {sum(vals)/len(vals):.0f} BPM, Min: {min(vals)} BPM, Max: {max(vals)} BPM ({len(vals)} readings)"

    elif metric == "sleep":
        sessions = records
        if not sessions:
            return "No sleep data."
        lines = []
        for s in sessions:
            dur = s.get("duration_minutes", 0)
            h, m = divmod(int(dur), 60)
            start = s.get("start_time", "unknown")[:16].replace("T", " ")
            stages = s.get("stages", {})
            stage_str = ", ".join(f"{k}: {v:.0f}m" for k, v in stages.items()) if isinstance(stages, dict) else ""
            lines.append(f"  {start}: {h}h {m}m" + (f" ({stage_str})" if stage_str else ""))
        total_min = sum(s.get("duration_minutes", 0) for s in sessions)
        th, tm = divmod(int(total_min / max(len(sessions), 1)), 60)
        lines.insert(0, f"Sleep sessions: {len(sessions)}, Avg: {th}h {tm}m/night")
        return "\n".join(lines)

    elif metric in ("spo2", "hrv", "stress"):
        vals = [r["value"] for r in records if r.get("value")]
        if not vals:
            return f"No {metric} data."
        unit = {"spo2": "%", "hrv": "ms", "stress": ""}[metric]
        return f"{metric.upper()} — Avg: {sum(vals)/len(vals):.1f}{unit}, Min: {min(vals)}{unit}, Max: {max(vals)}{unit}"

    elif metric == "calories":
        total = sum(r.get("value", 0) for r in records)
        return f"Calories burned: {total:,.0f} kcal ({total/max(len(set(r.get('time','')[:10] for r in records)),1):,.0f} kcal/day avg)"

    elif metric == "distance":
        total_m = sum(r.get("value_meters", 0) for r in records)
        return f"Distance: {total_m/1000:.1f} km ({total_m:.0f} meters)"

    elif metric == "skin_temperature":
        vals = [r["value_celsius"] for r in records if r.get("value_celsius")]
        if not vals:
            return "No skin temperature data."
        return f"Skin temp — Avg: {sum(vals)/len(vals):.1f}°C, Min: {min(vals):.1f}°C, Max: {max(vals):.1f}°C"

    return f"Unknown metric: {metric}"


def full_summary(data, days):
    """Generate a summary across all available metrics."""
    lines = [f"=== Fitness Summary (last {days} day{'s' if days > 1 else ''}) ===\n"]
    metrics = ["steps", "heart_rate", "sleep", "spo2", "hrv", "calories", "distance", "skin_temperature", "stress"]
    for m in metrics:
        records = filter_by_days(data.get(m, []), days)
        if records:
            lines.append(f"📊 {m.replace('_', ' ').title()}:")
            lines.append(summarize_metric(records, m))
            lines.append("")
    if len(lines) == 1:
        lines.append("No data available for this period.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True, help="User's question")
    parser.add_argument("--metric", help="Specific metric to query")
    parser.add_argument("--days", type=int, default=1, help="Number of days to look back")
    args = parser.parse_args()

    data = load_data()

    if args.metric:
        records = filter_by_days(data.get(args.metric, []), args.days)
        print(summarize_metric(records, args.metric))
    else:
        print(full_summary(data, args.days))


if __name__ == "__main__":
    main()
