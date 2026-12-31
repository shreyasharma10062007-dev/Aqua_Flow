"""AquaFlow SQLite database layer & realistic pilot seed data."""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.analytics import validate_reading

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DB_PATH = Path(__file__).resolve().parent / "aquaflow.db"
SAMPLE_CSV_PATH = DATA_DIR / "sample_water_data.csv"

SEED_ZONES = [
    {
        "zone_id": "civil-hospital",
        "name": "Civil Hospital",
        "short_name": "Hospital",
        "category": "Essential",
        "population": 640,
        "priority": "essential",
        "map_x": 495,
        "map_y": 115,
        "lat": 28.6242,
        "lng": 77.2215,
        "notes": "24/7 clinical & emergency wing. Must never drop below 100% baseline need.",
    },
    {
        "zone_id": "north-hostel",
        "name": "North Hostel",
        "short_name": "N. Hostel",
        "category": "Residential",
        "population": 1480,
        "priority": "high",
        "map_x": 215,
        "map_y": 100,
        "lat": 28.6268,
        "lng": 77.1965,
        "notes": "Two student blocks plus dining hall. Morning peaks between 6:30 and 9:00 AM.",
    },
    {
        "zone_id": "market-square",
        "name": "Market Square",
        "short_name": "Market",
        "category": "Commercial",
        "population": 960,
        "priority": "standard",
        "map_x": 665,
        "map_y": 215,
        "lat": 28.6132,
        "lng": 77.2298,
        "notes": "Retail shops & eateries. Noticeable weekend jump in water demand.",
    },
    {
        "zone_id": "shastri-nagar",
        "name": "Shastri Nagar",
        "short_name": "Shastri N.",
        "category": "Residential",
        "population": 2150,
        "priority": "high",
        "map_x": 150,
        "map_y": 265,
        "lat": 28.6105,
        "lng": 77.1912,
        "notes": "Dense family housing. One manual meter sheet missing mid-month.",
    },
    {
        "zone_id": "east-colony",
        "name": "East Colony",
        "short_name": "E. Colony",
        "category": "Residential",
        "population": 1620,
        "priority": "standard",
        "map_x": 480,
        "map_y": 325,
        "lat": 28.6008,
        "lng": 77.2192,
        "notes": "Low-leak upgraded main line; reliable daily surplus buffer.",
    },
    {
        "zone_id": "green-park",
        "name": "Green Park",
        "short_name": "Green Park",
        "category": "Campus",
        "population": 410,
        "priority": "low",
        "map_x": 295,
        "map_y": 360,
        "lat": 28.5994,
        "lng": 77.2005,
        "notes": "Parks & community grounds. Irrigation can pause temporarily during shortages.",
    },
]


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _generate_sample_csv(days: int = 21) -> None:
    """Create a realistic 21-day sample water log CSV."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    end_date = date.today()
    start_date = end_date - timedelta(days=days - 1)

    rows: list[dict[str, Any]] = []
    for i in range(days):
        d = start_date + timedelta(days=i)
        ds = d.isoformat()
        is_weekend = d.weekday() >= 5
        wave = math.sin(i * 0.62)

        # Civil Hospital: tight margin, steady high essential demand
        h_sup = round(92 + (1 if i % 4 == 0 else 0), 1)
        h_use = round(84.5 + 0.36 * i + (1.8 if i >= days - 3 else 0) + wave * 1.4, 1)
        rows.append(
            {
                "date": ds,
                "zone_id": "civil-hospital",
                "supply_kl": h_sup,
                "consumption_kl": h_use,
                "operator": "R. Verma",
                "note": "Laundry unit peak" if i == days - 2 else ("Boiler refill" if i == days - 5 else ""),
            }
        )

        # North Hostel: uneven rising usage over last week -> clear CRITICAL alert
        ramp = max(0, i - (days - 8)) * 3.1
        nh_sup = round(102.0, 1)
        nh_use = round(91.0 + wave * 2.2 + ramp + (3.2 if is_weekend else 0), 1)
        nh_note = ""
        if i == days - 1:
            nh_note = "Overhead tank overflow reported by warden"
        elif i == days - 3:
            nh_note = "Evening pressure complaint in Block B"
        rows.append(
            {
                "date": ds,
                "zone_id": "north-hostel",
                "supply_kl": nh_sup,
                "consumption_kl": nh_use,
                "operator": "A. Khan",
                "note": nh_note,
            }
        )

        # Market Square: moderate drift + weekend jump -> WATCH alert
        m_sup = round(74.0, 1)
        m_use = round(61.5 + 0.42 * i + (7.5 if is_weekend else 0) + wave * 1.8, 1)
        m_note = ""
        if i == days - 9:
            # Intentional spike to demonstrate outlier validation flag
            m_use = 131.0
            m_note = "Pipe washout & market festival day — meter re-checked"
        rows.append(
            {
                "date": ds,
                "zone_id": "market-square",
                "supply_kl": m_sup,
                "consumption_kl": m_use,
                "operator": "S. Patel",
                "note": m_note,
            }
        )

        # Shastri Nagar: balanced residential, 1 intentional missing day for Data Health demo
        if i != days - 8:
            sn_sup = round(132.0, 1)
            sn_use = round(115.0 + wave * 3.1 + (2.5 if is_weekend else 0), 1)
            rows.append(
                {
                    "date": ds,
                    "zone_id": "shastri-nagar",
                    "supply_kl": sn_sup,
                    "consumption_kl": sn_use,
                    "operator": "M. Joshi",
                    "note": "",
                }
            )

        # East Colony: healthy surplus buffer
        ec_sup = round(112.0, 1)
        ec_use = round(84.5 + wave * 2.4 + (1.8 if is_weekend else 0), 1)
        rows.append(
            {
                "date": ds,
                "zone_id": "east-colony",
                "supply_kl": ec_sup,
                "consumption_kl": ec_use,
                "operator": "R. Verma",
                "note": "Steady line pressure" if i == days - 1 else "",
            }
        )

        # Green Park: large buffer, 1 intentional missing day for Data Health demo
        if i != days - 13:
            gp_sup = round(58.0, 1)
            gp_use = round(34.5 + wave * 2.2 - (2.0 if is_weekend else 0), 1)
            rows.append(
                {
                    "date": ds,
                    "zone_id": "green-park",
                    "supply_kl": gp_sup,
                    "consumption_kl": gp_use,
                    "operator": "K. Nair",
                    "note": "Morning irrigation shortened" if i == days - 2 else "",
                }
            )

    with SAMPLE_CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["date", "zone_id", "supply_kl", "consumption_kl", "operator", "note"]
        )
        writer.writeheader()
        writer.writerows(rows)


def init_db(force_reseed: bool = False) -> None:
    """Create tables and seed sample areas + 21-day CSV data if empty."""
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS zones (
                zone_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                short_name TEXT NOT NULL,
                category TEXT NOT NULL,
                population INTEGER NOT NULL DEFAULT 500,
                priority TEXT NOT NULL DEFAULT 'standard',
                map_x REAL NOT NULL DEFAULT 300,
                map_y REAL NOT NULL DEFAULT 200,
                lat REAL NOT NULL DEFAULT 28.6139,
                lng REAL NOT NULL DEFAULT 77.2090,
                notes TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                zone_id TEXT NOT NULL,
                supply_kl REAL NOT NULL,
                consumption_kl REAL NOT NULL,
                operator TEXT NOT NULL DEFAULT 'Operator',
                note TEXT NOT NULL DEFAULT '',
                quality_status TEXT NOT NULL DEFAULT 'ok',
                quality_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(date, zone_id),
                FOREIGN KEY(zone_id) REFERENCES zones(zone_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                zone_id TEXT NOT NULL,
                date_raised TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                acknowledged_at TEXT,
                resolved_at TEXT,
                response_minutes INTEGER,
                field_note TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(zone_id) REFERENCES zones(zone_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS allocation_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_date TEXT NOT NULL,
                reviewer TEXT NOT NULL,
                total_pool_kl REAL NOT NULL,
                gap_closed_kl REAL NOT NULL,
                protect_essential INTEGER NOT NULL DEFAULT 1,
                notes TEXT NOT NULL DEFAULT '',
                allocations_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'approved',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS validation_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                total_rows INTEGER NOT NULL,
                accepted_rows INTEGER NOT NULL,
                flagged_rows INTEGER NOT NULL,
                rejected_rows INTEGER NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.commit()

        # Migrate existing zones table to add lat/lng if created before Maps support
        cols = {row[1] for row in conn.execute("PRAGMA table_info(zones)").fetchall()}
        if "lat" not in cols:
            conn.execute("ALTER TABLE zones ADD COLUMN lat REAL NOT NULL DEFAULT 28.6139")
        if "lng" not in cols:
            conn.execute("ALTER TABLE zones ADD COLUMN lng REAL NOT NULL DEFAULT 77.2090")
        for z in SEED_ZONES:
            conn.execute(
                "UPDATE zones SET lat = ?, lng = ? WHERE zone_id = ?",
                (z["lat"], z["lng"], z["zone_id"]),
            )
        conn.commit()

        existing_zones = conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0]
        if force_reseed or existing_zones == 0:
            conn.executescript(
                """
                DELETE FROM alerts;
                DELETE FROM readings;
                DELETE FROM allocation_plans;
                DELETE FROM validation_logs;
                DELETE FROM zones;
                """
            )
            for z in SEED_ZONES:
                conn.execute(
                    """
                    INSERT INTO zones (zone_id, name, short_name, category, population, priority, map_x, map_y, lat, lng, notes)
                    VALUES (:zone_id, :name, :short_name, :category, :population, :priority, :map_x, :map_y, :lat, :lng, :notes)
                    """,
                    z,
                )
            conn.commit()

            _generate_sample_csv(21)
            known = {z["zone_id"] for z in SEED_ZONES}
            baselines: dict[str, list[float]] = {z["zone_id"]: [] for z in SEED_ZONES}

            with SAMPLE_CSV_PATH.open("r", encoding="utf-8") as f:
                raw_rows = list(csv.DictReader(f))

            for r in raw_rows:
                try:
                    baselines[r["zone_id"]].append(float(r["consumption_kl"]))
                except (KeyError, ValueError):
                    pass

            avg_map = {
                zid: (sum(vals) / len(vals)) if vals else 0.0 for zid, vals in baselines.items()
            }
            now_iso = datetime.now().isoformat(timespec="seconds")
            accepted = 0
            flagged = 0
            rejected = 0
            details = []

            for r in raw_rows:
                res = validate_reading(r, known_zones=known, zone_baselines=avg_map)
                if res["valid"] and res["cleaned"]:
                    c = res["cleaned"]
                    conn.execute(
                        """
                        INSERT INTO readings (date, zone_id, supply_kl, consumption_kl, operator, note, quality_status, quality_note, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            c["date"],
                            c["zone_id"],
                            c["supply_kl"],
                            c["consumption_kl"],
                            c["operator"],
                            c["note"],
                            c["quality_status"],
                            c["quality_note"],
                            now_iso,
                        ),
                    )
                    accepted += 1
                    if c["quality_status"] == "flagged":
                        flagged += 1
                        details.append(f"{c['date']} · {c['zone_id']}: {c['quality_note']}")
                else:
                    rejected += 1
                    details.append(f"Rejected {r}: {'; '.join(res['errors'])}")

            # Log seed validation summary
            conn.execute(
                """
                INSERT INTO validation_logs (source, total_rows, accepted_rows, flagged_rows, rejected_rows, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "sample_water_data.csv (Initial Seed)",
                    len(raw_rows),
                    accepted,
                    flagged,
                    rejected,
                    json.dumps(details),
                    now_iso,
                ),
            )

            # Seed realistic historical alert records so Pilot Metrics show real response times
            today = date.today()
            hist_alerts = [
                (
                    "market-square",
                    (today - timedelta(days=9)).isoformat(),
                    "watch",
                    "Sudden meter spike flagged",
                    "Festival washout caused consumption to hit 131.0 kL (77% above supply). Verified on site.",
                    "resolved",
                    (today - timedelta(days=9)).isoformat() + "T08:15:00",
                    (today - timedelta(days=9)).isoformat() + "T08:52:00",
                    (today - timedelta(days=9)).isoformat() + "T12:10:00",
                    37,
                    "Field team verified hydrant washout; readings normal next morning.",
                ),
                (
                    "shastri-nagar",
                    (today - timedelta(days=8)).isoformat(),
                    "watch",
                    "Missing daily reading sheet",
                    "No supply or usage record logged for Shastri Nagar on this date.",
                    "resolved",
                    (today - timedelta(days=8)).isoformat() + "T09:00:00",
                    (today - timedelta(days=8)).isoformat() + "T10:05:00",
                    (today - timedelta(days=7)).isoformat() + "T09:20:00",
                    65,
                    "Paper register delayed; flagged in Data Health audit.",
                ),
                (
                    "north-hostel",
                    (today - timedelta(days=2)).isoformat(),
                    "critical",
                    "Rising usage exceeds supply",
                    "North Hostel consumption climbed sharply over 5 days and moved past its 102 kL daily allocation.",
                    "acknowledged",
                    (today - timedelta(days=2)).isoformat() + "T07:45:00",
                    (today - timedelta(days=2)).isoformat() + "T08:14:00",
                    None,
                    29,
                    "Warden inspecting Block B rooftop float valve today.",
                ),
                (
                    "civil-hospital",
                    (today - timedelta(days=1)).isoformat(),
                    "critical",
                    "Tight margin on essential line",
                    "Civil Hospital is running above 97% of daily supply. Protect minimum reserve in today's plan.",
                    "open",
                    (today - timedelta(days=1)).isoformat() + "T08:20:00",
                    None,
                    None,
                    None,
                    "",
                ),
                (
                    "market-square",
                    today.isoformat(),
                    "watch",
                    "Weekend demand pressure",
                    "Market Square usage is trending upward and nearing daily supply capacity.",
                    "open",
                    today.isoformat() + "T08:05:00",
                    None,
                    None,
                    None,
                    "",
                ),
            ]
            for a in hist_alerts:
                conn.execute(
                    """
                    INSERT INTO alerts (zone_id, date_raised, severity, title, message, status, created_at, acknowledged_at, resolved_at, response_minutes, field_note)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    a,
                )

            conn.commit()
    finally:
        conn.close()


def fetch_zones(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM zones ORDER BY name ASC").fetchall()
    return [dict(r) for r in rows]


def fetch_readings(
    conn: sqlite3.Connection, zone_id: str | None = None, days: int | None = None
) -> list[dict[str, Any]]:
    query = "SELECT r.*, z.name AS zone_name, z.priority AS zone_priority FROM readings r JOIN zones z ON z.zone_id = r.zone_id"
    clauses = []
    params: list[Any] = []
    if zone_id:
        clauses.append("r.zone_id = ?")
        params.append(zone_id)
    if days and days > 0:
        cutoff = (date.today() - timedelta(days=days - 1)).isoformat()
        clauses.append("r.date >= ?")
        params.append(cutoff)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY r.date DESC, z.name ASC"
    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def fetch_zone_baselines(conn: sqlite3.Connection) -> dict[str, float]:
    rows = conn.execute(
        "SELECT zone_id, AVG(consumption_kl) AS avg_use FROM readings GROUP BY zone_id"
    ).fetchall()
    return {r["zone_id"]: float(r["avg_use"] or 0.0) for r in rows}


def fetch_existing_pairs(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    rows = conn.execute("SELECT date, zone_id FROM readings").fetchall()
    return {(r["date"], r["zone_id"]) for r in rows}


def upsert_reading(conn: sqlite3.Connection, cleaned: dict[str, Any]) -> dict[str, Any]:
    now_iso = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO readings (date, zone_id, supply_kl, consumption_kl, operator, note, quality_status, quality_note, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(date, zone_id) DO UPDATE SET
            supply_kl = excluded.supply_kl,
            consumption_kl = excluded.consumption_kl,
            operator = excluded.operator,
            note = excluded.note,
            quality_status = excluded.quality_status,
            quality_note = excluded.quality_note,
            created_at = excluded.created_at
        """,
        (
            cleaned["date"],
            cleaned["zone_id"],
            cleaned["supply_kl"],
            cleaned["consumption_kl"],
            cleaned["operator"],
            cleaned["note"],
            cleaned["quality_status"],
            cleaned["quality_note"],
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT r.*, z.name AS zone_name FROM readings r JOIN zones z ON z.zone_id = r.zone_id WHERE r.date = ? AND r.zone_id = ?",
        (cleaned["date"], cleaned["zone_id"]),
    ).fetchone()
    return dict(row) if row else cleaned


def fetch_alerts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT a.*, z.name AS zone_name, z.priority AS zone_priority, z.category AS zone_category
        FROM alerts a
        JOIN zones z ON z.zone_id = a.zone_id
        ORDER BY
            CASE a.status WHEN 'open' THEN 0 WHEN 'acknowledged' THEN 1 ELSE 2 END,
            CASE a.severity WHEN 'critical' THEN 0 WHEN 'watch' THEN 1 ELSE 2 END,
            a.date_raised DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_plans(conn: sqlite3.Connection, limit: int = 10) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM allocation_plans ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["allocations"] = json.loads(d.pop("allocations_json"))
        d["protect_essential"] = bool(d["protect_essential"])
        out.append(d)
    return out


def fetch_validation_logs(conn: sqlite3.Connection, limit: int = 12) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM validation_logs ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["details"] = json.loads(d.pop("details_json"))
        out.append(d)
    return out
