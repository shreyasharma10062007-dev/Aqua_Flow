"""AquaFlow HTTP Server — REST API + static frontend server.

Runs out-of-the-box with Python 3.10+ standard library (zero pip installs required).
Start with: python -m backend.server
"""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import re
import sys
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean, median
from typing import Any
from urllib.parse import parse_qs, urlparse

# Ensure project root is importable whether invoked as `python backend/server.py` or `python -m backend.server`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.analytics import analyze_zone, build_allocation_plan, validate_reading
from backend.assistant import _load_env_file, ask_aqua
from backend.db import (
    SAMPLE_CSV_PATH,
    fetch_alerts,
    fetch_existing_pairs,
    fetch_plans,
    fetch_readings,
    fetch_validation_logs,
    fetch_zone_baselines,
    fetch_zones,
    get_conn,
    init_db,
    upsert_reading,
)

FRONTEND_DIR = ROOT_DIR / "frontend"

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


def _compute_dashboard(
    days: int = 21,
    zone_filter: str | None = None,
    demand_mult: float = 1.0,
    supply_mult: float = 1.0,
) -> dict[str, Any]:
    conn = get_conn()
    try:
        zones = fetch_zones(conn)
        all_readings = fetch_readings(conn)
        alerts = fetch_alerts(conn)
        plans = fetch_plans(conn, limit=5)
    finally:
        conn.close()

    if not all_readings:
        ref_date = date.today().isoformat()
    else:
        ref_date = max(r["date"] for r in all_readings)

    end_d = date.fromisoformat(ref_date)
    start_d = end_d - timedelta(days=max(1, days) - 1)
    start_iso = start_d.isoformat()

    window_readings = [r for r in all_readings if r["date"] >= start_iso]
    expected_dates = [(start_d + timedelta(days=i)).isoformat() for i in range(days)]

    by_zone: dict[str, list[dict[str, Any]]] = {z["zone_id"]: [] for z in zones}
    for r in window_readings:
        if r["zone_id"] in by_zone:
            by_zone[r["zone_id"]].append(r)

    zone_summaries = [
        analyze_zone(
            z,
            by_zone[z["zone_id"]],
            expected_days=days,
            reference_date=ref_date,
            demand_multiplier=demand_mult,
            supply_multiplier=supply_mult,
        )
        for z in zones
    ]
    zone_summaries.sort(key=lambda z: (-z["risk_score"], z["name"]))

    # Daily aggregate series (optionally filtered to one zone)
    series_rows = (
        [r for r in window_readings if r["zone_id"] == zone_filter]
        if zone_filter
        else window_readings
    )
    daily_map: dict[str, dict[str, float]] = {}
    for d in expected_dates:
        daily_map[d] = {"supply_kl": 0.0, "consumption_kl": 0.0, "count": 0}
    for r in series_rows:
        slot = daily_map.setdefault(r["date"], {"supply_kl": 0.0, "consumption_kl": 0.0, "count": 0})
        slot["supply_kl"] += r["supply_kl"] * supply_mult
        slot["consumption_kl"] += r["consumption_kl"] * demand_mult
        slot["count"] += 1

    daily_series = [
        {
            "date": d,
            "supply_kl": round(vals["supply_kl"], 1),
            "consumption_kl": round(vals["consumption_kl"], 1),
            "gap_kl": round(vals["supply_kl"] - vals["consumption_kl"], 1),
            "zones_reported": int(vals["count"]),
        }
        for d, vals in sorted(daily_map.items())
        if vals["count"] > 0
    ]

    # 3-day aggregate forecast
    target_zones = (
        [z for z in zone_summaries if z["zone_id"] == zone_filter]
        if zone_filter
        else zone_summaries
    )
    forecast_series = []
    for step_idx in range(3):
        f_date = (end_d + timedelta(days=step_idx + 1)).isoformat()
        f_sup = sum(
            z["forecast_3d_series"][step_idx]["projected_supply_kl"]
            for z in target_zones
            if len(z["forecast_3d_series"]) > step_idx
        )
        f_use = sum(
            z["forecast_3d_series"][step_idx]["projected_usage_kl"]
            for z in target_zones
            if len(z["forecast_3d_series"]) > step_idx
        )
        forecast_series.append(
            {
                "date": f_date,
                "supply_kl": round(f_sup, 1),
                "consumption_kl": round(f_use, 1),
                "gap_kl": round(f_sup - f_use, 1),
                "is_forecast": True,
            }
        )

    # Top-line KPIs (all zones, latest day)
    total_supply = round(sum(z["latest_supply"] for z in zone_summaries), 1)
    total_usage = round(sum(z["latest_usage"] for z in zone_summaries), 1)
    net_balance = round(total_supply - total_usage, 1)
    total_deficit = round(sum(max(0.0, z["latest_usage"] - z["latest_supply"]) for z in zone_summaries), 1)

    critical_zones = [z for z in zone_summaries if z["risk_level"] == "critical"]
    watch_zones = [z for z in zone_summaries if z["risk_level"] == "watch"]
    balanced_zones = [z for z in zone_summaries if z["risk_level"] == "balanced"]

    open_alerts = [a for a in alerts if a["status"] in ("open", "acknowledged")]
    response_times = [a["response_minutes"] for a in alerts if a.get("response_minutes") is not None]
    median_response = int(round(median(response_times))) if response_times else None

    avg_completeness = (
        round(mean(z["completeness_pct"] for z in zone_summaries), 1) if zone_summaries else 0.0
    )
    overall_trend = (
        round(mean(z["trend_pct"] for z in zone_summaries if z["history_days"] > 0), 1)
        if any(z["history_days"] > 0 for z in zone_summaries)
        else 0.0
    )

    # Plain-English hero headline
    if critical_zones:
        top = critical_zones[0]
        count = len(critical_zones)
        noun = "zone needs" if count == 1 else "zones need"
        if top["net_balance"] < 0:
            headline = (
                f"{count} {noun} attention today — {top['name']} is "
                f"{abs(top['net_balance']):.1f} kL over its daily supply."
            )
        else:
            headline = (
                f"{count} {noun} attention today — {top['name']} is running at "
                f"{top['usage_ratio_pct']:.0f}% of supply."
            )
    elif watch_zones:
        headline = f"Supply is holding steady, with {len(watch_zones)} zone(s) on early watch."
    else:
        headline = "All monitored zones are balanced today with healthy reserve margins."

    # Allocation preview for current state
    allocation = build_allocation_plan(zone_summaries, total_available_kl=total_supply, protect_essential=True)

    return {
        "reference_date": ref_date,
        "window_days": days,
        "demand_mult": demand_mult,
        "supply_mult": supply_mult,
        "headline": headline,
        "kpis": {
            "total_supply_kl": total_supply,
            "total_usage_kl": total_usage,
            "net_balance_kl": net_balance,
            "total_deficit_kl": total_deficit,
            "critical_count": len(critical_zones),
            "watch_count": len(watch_zones),
            "balanced_count": len(balanced_zones),
            "open_alerts_count": len(open_alerts),
            "total_alerts_raised": len(alerts),
            "median_response_min": median_response,
            "avg_completeness_pct": avg_completeness,
            "overall_trend_pct": overall_trend,
            "history_days": max((z["history_days"] for z in zone_summaries), default=0),
            "total_population": sum(z["population"] for z in zone_summaries),
        },
        "zones": zone_summaries,
        "daily_series": daily_series,
        "forecast_series": forecast_series,
        "alerts": alerts,
        "allocation": allocation,
        "recent_plans": plans,
    }


def _compute_data_health(days: int = 21) -> dict[str, Any]:
    conn = get_conn()
    try:
        zones = fetch_zones(conn)
        all_readings = fetch_readings(conn)
        alerts = fetch_alerts(conn)
        logs = fetch_validation_logs(conn, limit=15)
    finally:
        conn.close()

    ref_date = max((r["date"] for r in all_readings), default=date.today().isoformat())
    end_d = date.fromisoformat(ref_date)
    start_d = end_d - timedelta(days=days - 1)
    expected_dates = [(start_d + timedelta(days=i)).isoformat() for i in range(days)]

    present = {(r["date"], r["zone_id"]) for r in all_readings}
    missing_entries = []
    zone_health = []
    for z in zones:
        zid = z["zone_id"]
        z_rows = [r for r in all_readings if r["zone_id"] == zid and r["date"] >= start_d.isoformat()]
        missing_dates = [d for d in expected_dates if (d, zid) not in present]
        for md in missing_dates:
            missing_entries.append({"date": md, "zone_id": zid, "zone_name": z["name"]})
        flagged = sum(1 for r in z_rows if r["quality_status"] == "flagged")
        completeness = round(((days - len(missing_dates)) / max(1, days)) * 100.0, 1)
        zone_health.append(
            {
                "zone_id": zid,
                "name": z["name"],
                "expected_days": days,
                "recorded_days": days - len(missing_dates),
                "missing_days": len(missing_dates),
                "missing_dates": missing_dates,
                "flagged_rows": flagged,
                "completeness_pct": completeness,
            }
        )

    flagged_records = [r for r in all_readings if r["quality_status"] == "flagged"]
    response_times = [a["response_minutes"] for a in alerts if a.get("response_minutes") is not None]

    # Daily aggregate supply-demand gap trend for Pilot Metrics chart
    gap_trend = []
    for d in expected_dates:
        day_rows = [r for r in all_readings if r["date"] == d]
        if day_rows:
            sup = sum(r["supply_kl"] for r in day_rows)
            use = sum(r["consumption_kl"] for r in day_rows)
            gap_trend.append(
                {
                    "date": d,
                    "supply_kl": round(sup, 1),
                    "consumption_kl": round(use, 1),
                    "gap_kl": round(sup - use, 1),
                }
            )

    return {
        "reference_date": ref_date,
        "window_days": days,
        "total_expected": len(zones) * days,
        "total_recorded": sum(zh["recorded_days"] for zh in zone_health),
        "total_missing": len(missing_entries),
        "total_flagged": len(flagged_records),
        "overall_completeness_pct": round(
            mean(zh["completeness_pct"] for zh in zone_health), 1
        )
        if zone_health
        else 0.0,
        "zone_health": zone_health,
        "missing_entries": sorted(missing_entries, key=lambda x: x["date"], reverse=True),
        "flagged_records": flagged_records,
        "validation_logs": logs,
        "pilot_metrics": {
            "alerts_raised": len(alerts),
            "alerts_resolved": sum(1 for a in alerts if a["status"] == "resolved"),
            "alerts_open": sum(1 for a in alerts if a["status"] in ("open", "acknowledged")),
            "median_response_min": int(round(median(response_times))) if response_times else None,
            "avg_response_min": int(round(mean(response_times))) if response_times else None,
            "latest_gap_kl": gap_trend[-1]["gap_kl"] if gap_trend else 0.0,
            "gap_trend": gap_trend,
        },
    }


def _maybe_raise_alert(conn, cleaned: dict[str, Any]) -> dict[str, Any] | None:
    """Automatically raise or update an alert if a newly logged reading looks risky."""
    zones = {z["zone_id"]: z for z in fetch_zones(conn)}
    zone = zones.get(cleaned["zone_id"])
    if not zone:
        return None
    z_rows = fetch_readings(conn, zone_id=cleaned["zone_id"], days=21)
    summary = analyze_zone(zone, z_rows, expected_days=21, reference_date=cleaned["date"])

    if summary["risk_level"] in ("critical", "watch"):
        existing = conn.execute(
            """
            SELECT id FROM alerts
            WHERE zone_id = ? AND status IN ('open', 'acknowledged') AND date_raised >= ?
            """,
            (cleaned["zone_id"], (date.today() - timedelta(days=2)).isoformat()),
        ).fetchone()
        if not existing:
            title = (
                "Shortage risk detected"
                if summary["risk_level"] == "critical"
                else "Rising usage flagged"
            )
            now_iso = datetime.now().isoformat(timespec="seconds")
            conn.execute(
                """
                INSERT INTO alerts (zone_id, date_raised, severity, title, message, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'open', ?)
                """,
                (cleaned["zone_id"], cleaned["date"], summary["risk_level"], title, summary["reason"], now_iso),
            )
            conn.commit()
            return {"zone": zone["name"], "severity": summary["risk_level"], "title": title}
    return None


class AquaFlowHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise log line
        print(f"[AquaFlow] {self.address_string()} - {format % args}")

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text: str, content_type: str, filename: str | None = None, status: int = 200) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def _serve_static(self, req_path: str) -> None:
        rel = req_path.lstrip("/")
        if not rel or rel == "index.html":
            target = FRONTEND_DIR / "index.html"
        else:
            target = (FRONTEND_DIR / rel).resolve()
            if not str(target).startswith(str(FRONTEND_DIR.resolve())):
                self.send_error(403, "Forbidden")
                return
            if not target.exists() or target.is_dir():
                target = FRONTEND_DIR / "index.html"

        if not target.exists():
            self.send_error(404, "Not found")
            return

        mime, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path == "/api/health":
                self._send_json({"ok": True, "service": "AquaFlow", "version": "1.0"})
                return

            if path == "/api/config":
                _load_env_file()
                maps_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
                self._send_json({"maps_enabled": bool(maps_key), "maps_api_key": maps_key})
                return

            if path == "/api/dashboard":
                days = max(3, min(90, int(qs.get("days", ["21"])[0])))
                zone_id = qs.get("zone_id", [None])[0] or None
                demand_mult = max(0.5, min(2.0, float(qs.get("demand_mult", ["1"])[0])))
                supply_mult = max(0.5, min(2.0, float(qs.get("supply_mult", ["1"])[0])))
                self._send_json(_compute_dashboard(days, zone_id, demand_mult, supply_mult))
                return

            if path == "/api/zones":
                conn = get_conn()
                try:
                    zones = fetch_zones(conn)
                finally:
                    conn.close()
                self._send_json({"zones": zones})
                return

            m_zone = re.match(r"^/api/zones/([a-z0-9\-]+)$", path)
            if m_zone:
                zid = m_zone.group(1)
                days = max(3, min(90, int(qs.get("days", ["21"])[0])))
                conn = get_conn()
                try:
                    zones = {z["zone_id"]: z for z in fetch_zones(conn)}
                    if zid not in zones:
                        self._send_json({"error": "Zone not found."}, status=404)
                        return
                    all_rows = fetch_readings(conn, zone_id=zid)
                    alerts = [a for a in fetch_alerts(conn) if a["zone_id"] == zid]
                finally:
                    conn.close()

                ref_date = max((r["date"] for r in all_rows), default=date.today().isoformat())
                cutoff = (date.fromisoformat(ref_date) - timedelta(days=days - 1)).isoformat()
                window = sorted([r for r in all_rows if r["date"] >= cutoff], key=lambda r: r["date"])
                summary = analyze_zone(zones[zid], window, expected_days=days, reference_date=ref_date)
                self._send_json({"zone": summary, "readings": window, "alerts": alerts})
                return

            if path == "/api/readings":
                zone_id = qs.get("zone_id", [None])[0] or None
                days_raw = qs.get("days", [None])[0]
                days = int(days_raw) if days_raw else None
                conn = get_conn()
                try:
                    rows = fetch_readings(conn, zone_id=zone_id, days=days)
                finally:
                    conn.close()
                self._send_json({"readings": rows, "count": len(rows)})
                return

            if path == "/api/readings/export":
                conn = get_conn()
                try:
                    rows = fetch_readings(conn)
                finally:
                    conn.close()
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(
                    ["date", "zone_id", "zone_name", "supply_kl", "consumption_kl", "operator", "note", "quality_status", "quality_note"]
                )
                for r in rows:
                    writer.writerow(
                        [
                            r["date"],
                            r["zone_id"],
                            r.get("zone_name", ""),
                            r["supply_kl"],
                            r["consumption_kl"],
                            r["operator"],
                            r["note"],
                            r["quality_status"],
                            r["quality_note"],
                        ]
                    )
                self._send_text(
                    buf.getvalue(),
                    "text/csv; charset=utf-8",
                    filename="aquaflow_records.csv",
                )
                return

            if path == "/api/sample-csv":
                if not SAMPLE_CSV_PATH.exists():
                    init_db(force_reseed=False)
                self._send_text(
                    SAMPLE_CSV_PATH.read_text(encoding="utf-8"),
                    "text/csv; charset=utf-8",
                    filename="sample_water_data.csv",
                )
                return

            if path == "/api/alerts":
                conn = get_conn()
                try:
                    alerts = fetch_alerts(conn)
                finally:
                    conn.close()
                self._send_json({"alerts": alerts})
                return

            if path == "/api/allocation/history":
                conn = get_conn()
                try:
                    plans = fetch_plans(conn, limit=15)
                finally:
                    conn.close()
                self._send_json({"plans": plans})
                return

            if path == "/api/data-health":
                days = max(7, min(90, int(qs.get("days", ["21"])[0])))
                self._send_json(_compute_data_health(days))
                return

            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            self._send_json({"error": "Endpoint not found."}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            payload = self._read_json()

            if path == "/api/readings/validate":
                rows = payload.get("rows")
                if rows is None:
                    rows = [payload]
                conn = get_conn()
                try:
                    known = {z["zone_id"] for z in fetch_zones(conn)}
                    existing = fetch_existing_pairs(conn)
                    baselines = fetch_zone_baselines(conn)
                finally:
                    conn.close()

                results = []
                for idx, row in enumerate(rows):
                    res = validate_reading(row, known_zones=known, existing_pairs=existing, zone_baselines=baselines)
                    results.append({"index": idx + 1, "raw": row, **res})
                self._send_json(
                    {
                        "total": len(results),
                        "valid_count": sum(1 for r in results if r["valid"]),
                        "warning_count": sum(1 for r in results if r["valid"] and r["warnings"]),
                        "error_count": sum(1 for r in results if not r["valid"]),
                        "results": results,
                    }
                )
                return

            if path == "/api/readings":
                conn = get_conn()
                try:
                    known = {z["zone_id"] for z in fetch_zones(conn)}
                    existing = fetch_existing_pairs(conn)
                    baselines = fetch_zone_baselines(conn)
                    res = validate_reading(payload, known_zones=known, existing_pairs=existing, zone_baselines=baselines)
                    if not res["valid"] or not res["cleaned"]:
                        self._send_json({"error": "Validation failed.", "details": res}, status=400)
                        return
                    saved = upsert_reading(conn, res["cleaned"])
                    new_alert = _maybe_raise_alert(conn, res["cleaned"])
                finally:
                    conn.close()
                self._send_json(
                    {
                        "reading": saved,
                        "warnings": res["warnings"],
                        "alert_raised": new_alert,
                    },
                    status=201,
                )
                return

            if path == "/api/readings/import":
                rows = payload.get("rows", [])
                source = str(payload.get("source", "Manual CSV Upload")).strip() or "CSV Upload"
                if not isinstance(rows, list) or not rows:
                    self._send_json({"error": "No rows supplied for import."}, status=400)
                    return

                conn = get_conn()
                try:
                    known = {z["zone_id"] for z in fetch_zones(conn)}
                    existing = fetch_existing_pairs(conn)
                    baselines = fetch_zone_baselines(conn)
                    accepted = 0
                    flagged = 0
                    rejected = 0
                    details = []
                    for i, row in enumerate(rows, start=1):
                        res = validate_reading(
                            row, known_zones=known, existing_pairs=existing, zone_baselines=baselines
                        )
                        if res["valid"] and res["cleaned"]:
                            upsert_reading(conn, res["cleaned"])
                            existing.add((res["cleaned"]["date"], res["cleaned"]["zone_id"]))
                            accepted += 1
                            if res["cleaned"]["quality_status"] == "flagged":
                                flagged += 1
                                details.append(
                                    f"Row {i} ({res['cleaned']['date']} · {res['cleaned']['zone_id']}): {res['cleaned']['quality_note']}"
                                )
                        else:
                            rejected += 1
                            details.append(f"Row {i} rejected: {'; '.join(res['errors'])}")

                    now_iso = datetime.now().isoformat(timespec="seconds")
                    conn.execute(
                        """
                        INSERT INTO validation_logs (source, total_rows, accepted_rows, flagged_rows, rejected_rows, details_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (source, len(rows), accepted, flagged, rejected, json.dumps(details[:40]), now_iso),
                    )
                    conn.commit()
                finally:
                    conn.close()

                self._send_json(
                    {
                        "source": source,
                        "total": len(rows),
                        "accepted": accepted,
                        "flagged": flagged,
                        "rejected": rejected,
                        "details": details[:40],
                    },
                    status=201,
                )
                return

            if path == "/api/allocation/preview":
                demand_mult = max(0.5, min(2.0, float(payload.get("demand_mult", 1.0))))
                supply_mult = max(0.5, min(2.0, float(payload.get("supply_mult", 1.0))))
                protect_essential = bool(payload.get("protect_essential", True))
                pool_override = payload.get("total_pool_kl")

                dash = _compute_dashboard(days=21, demand_mult=demand_mult, supply_mult=supply_mult)
                plan = build_allocation_plan(
                    dash["zones"],
                    total_available_kl=float(pool_override) if pool_override is not None else None,
                    protect_essential=protect_essential,
                )
                self._send_json({"plan": plan, "zones": dash["zones"]})
                return

            if path == "/api/allocation/approve":
                reviewer = str(payload.get("reviewer", "Water Operator")).strip() or "Water Operator"
                plan_date = str(payload.get("plan_date", date.today().isoformat())).strip()
                notes = str(payload.get("notes", "")).strip()
                total_pool = float(payload.get("total_pool_kl", 0))
                gap_closed = float(payload.get("gap_closed_kl", 0))
                protect_essential = 1 if payload.get("protect_essential", True) else 0
                allocations = payload.get("allocations", [])

                if not allocations:
                    self._send_json({"error": "Allocation list cannot be empty."}, status=400)
                    return

                now_iso = datetime.now().isoformat(timespec="seconds")
                conn = get_conn()
                try:
                    cur = conn.execute(
                        """
                        INSERT INTO allocation_plans (plan_date, reviewer, total_pool_kl, gap_closed_kl, protect_essential, notes, allocations_json, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'approved', ?)
                        """,
                        (
                            plan_date,
                            reviewer,
                            round(total_pool, 1),
                            round(gap_closed, 1),
                            protect_essential,
                            notes,
                            json.dumps(allocations),
                            now_iso,
                        ),
                    )
                    conn.commit()
                    plan_id = cur.lastrowid
                finally:
                    conn.close()

                self._send_json({"ok": True, "id": plan_id, "created_at": now_iso}, status=201)
                return

            if path == "/api/reset-demo":
                init_db(force_reseed=True)
                self._send_json({"ok": True, "message": "Demo dataset reset to 21-day pilot records."})
                return

            if path == "/api/assistant":
                question = str(payload.get("question", "")).strip()
                if not question:
                    self._send_json({"error": "Please enter a question."}, status=400)
                    return
                history = payload.get("history") if isinstance(payload.get("history"), list) else []
                dash = _compute_dashboard(days=21)
                result = ask_aqua(question, dash, history=history)
                self._send_json(result)
                return

            self._send_json({"error": "Endpoint not found."}, status=404)
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body."}, status=400)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            payload = self._read_json()

            m_alert = re.match(r"^/api/alerts/(\d+)$", path)
            if m_alert:
                aid = int(m_alert.group(1))
                status_val = str(payload.get("status", "")).strip()
                field_note = str(payload.get("field_note", "")).strip()
                if status_val not in ("open", "acknowledged", "resolved"):
                    self._send_json({"error": "Invalid status."}, status=400)
                    return

                conn = get_conn()
                try:
                    row = conn.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone()
                    if not row:
                        self._send_json({"error": "Alert not found."}, status=404)
                        return

                    now_dt = datetime.now()
                    now_iso = now_dt.isoformat(timespec="seconds")
                    ack_at = row["acknowledged_at"]
                    res_at = row["resolved_at"]
                    resp_min = row["response_minutes"]

                    if status_val in ("acknowledged", "resolved") and not ack_at:
                        ack_at = now_iso
                        try:
                            created_dt = datetime.fromisoformat(row["created_at"])
                            diff_min = max(1, int((now_dt - created_dt).total_seconds() // 60))
                            resp_min = min(diff_min, 1440)
                        except ValueError:
                            resp_min = 18

                    if status_val == "resolved":
                        res_at = now_iso
                    elif status_val == "open":
                        ack_at = None
                        res_at = None
                        resp_min = None

                    updated_note = field_note if "field_note" in payload else row["field_note"]
                    conn.execute(
                        """
                        UPDATE alerts
                        SET status = ?, acknowledged_at = ?, resolved_at = ?, response_minutes = ?, field_note = ?
                        WHERE id = ?
                        """,
                        (status_val, ack_at, res_at, resp_min, updated_note, aid),
                    )
                    conn.commit()
                    updated = conn.execute(
                        "SELECT a.*, z.name AS zone_name FROM alerts a JOIN zones z ON z.zone_id = a.zone_id WHERE a.id = ?",
                        (aid,),
                    ).fetchone()
                finally:
                    conn.close()
                self._send_json({"alert": dict(updated)})
                return

            m_zone = re.match(r"^/api/zones/([a-z0-9\-]+)$", path)
            if m_zone:
                zid = m_zone.group(1)
                conn = get_conn()
                try:
                    existing = conn.execute("SELECT * FROM zones WHERE zone_id = ?", (zid,)).fetchone()
                    if not existing:
                        self._send_json({"error": "Zone not found."}, status=404)
                        return
                    prio = str(payload.get("priority", existing["priority"])).strip().lower()
                    if prio not in ("essential", "high", "standard", "low"):
                        self._send_json({"error": "Invalid priority."}, status=400)
                        return
                    notes = str(payload.get("notes", existing["notes"])).strip()
                    conn.execute(
                        "UPDATE zones SET priority = ?, notes = ? WHERE zone_id = ?",
                        (prio, notes, zid),
                    )
                    conn.commit()
                    updated = conn.execute("SELECT * FROM zones WHERE zone_id = ?", (zid,)).fetchone()
                finally:
                    conn.close()
                self._send_json({"zone": dict(updated)})
                return

            self._send_json({"error": "Endpoint not found."}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        m_read = re.match(r"^/api/readings/(\d+)$", parsed.path)
        if m_read:
            rid = int(m_read.group(1))
            conn = get_conn()
            try:
                conn.execute("DELETE FROM readings WHERE id = ?", (rid,))
                conn.commit()
            finally:
                conn.close()
            self._send_json({"ok": True, "deleted_id": rid})
            return
        self._send_json({"error": "Endpoint not found."}, status=404)


def run_server(port: int = 8000) -> None:
    init_db(force_reseed=False)
    server = ThreadingHTTPServer(("127.0.0.1", port), AquaFlowHandler)
    print(f"AquaFlow server running at http://localhost:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down AquaFlow server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    port_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    run_server(port_arg)
