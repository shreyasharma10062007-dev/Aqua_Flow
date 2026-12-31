"""AquaFlow Analytics & Validation Engine.

Pure-Python statistical and planning module covering:
- Input validation (missing, negative, extreme outlier, duplicate checks)
- Rolling trend & linear regression demand slope
- Short-term (3-day) demand forecast with confidence grading
- Transparent shortage risk scoring & plain-English explanations
- Reviewable supply reallocation suggestions with local priority floors
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from statistics import mean, pstdev
from typing import Any

PRIORITY_WEIGHTS = {
    "essential": 1.6,
    "high": 1.25,
    "standard": 1.0,
    "low": 0.7,
}

PRIORITY_MIN_RATIO = {
    "essential": 1.00,  # Hospital must never drop below 100% of need
    "high": 0.90,
    "standard": 0.80,
    "low": 0.55,
}


def validate_reading(
    row: dict[str, Any],
    known_zones: set[str],
    existing_pairs: set[tuple[str, str]] | None = None,
    zone_baselines: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Validate a single daily supply/consumption record.

    Returns dict with keys: valid (bool), errors (list[str]), warnings (list[str]),
    cleaned (dict | None).
    """
    errors: list[str] = []
    warnings: list[str] = []

    raw_date = str(row.get("date", "") or "").strip()
    zone_id = str(row.get("zone_id", "") or "").strip()
    raw_supply = row.get("supply_kl", "")
    raw_usage = row.get("consumption_kl", "")
    note = str(row.get("note", "") or "").strip()
    operator = str(row.get("operator", "") or "").strip() or "Operator"

    # Date check
    parsed_date: str | None = None
    if not raw_date:
        errors.append("Missing date.")
    else:
        try:
            d = date.fromisoformat(raw_date)
            if d > date.today() + timedelta(days=1):
                warnings.append("Date is in the future — please double-check.")
            parsed_date = d.isoformat()
        except ValueError:
            errors.append(f"Invalid date format '{raw_date}' (use YYYY-MM-DD).")

    # Zone check
    if not zone_id:
        errors.append("Missing zone ID.")
    elif known_zones and zone_id not in known_zones:
        errors.append(f"Unknown zone '{zone_id}'.")

    # Numeric checks
    supply_val: float | None = None
    usage_val: float | None = None

    if raw_supply is None or str(raw_supply).strip() == "":
        errors.append("Missing supply (kL) value.")
    else:
        try:
            supply_val = float(raw_supply)
            if math.isnan(supply_val) or math.isinf(supply_val):
                errors.append("Supply must be a finite number.")
            elif supply_val < 0:
                errors.append("Supply cannot be negative.")
            elif supply_val == 0:
                warnings.append("Zero supply recorded — check if line was shut off.")
            elif supply_val > 2000:
                warnings.append("Unusually large supply (>2,000 kL) — verify unit.")
        except (TypeError, ValueError):
            errors.append(f"Supply '{raw_supply}' is not a valid number.")

    if raw_usage is None or str(raw_usage).strip() == "":
        errors.append("Missing consumption (kL) value.")
    else:
        try:
            usage_val = float(raw_usage)
            if math.isnan(usage_val) or math.isinf(usage_val):
                errors.append("Consumption must be a finite number.")
            elif usage_val < 0:
                errors.append("Consumption cannot be negative.")
            elif usage_val == 0:
                warnings.append("Zero consumption recorded — possible meter outage.")
            elif usage_val > 2000:
                warnings.append("Unusually large consumption (>2,000 kL) — verify unit.")
        except (TypeError, ValueError):
            errors.append(f"Consumption '{raw_usage}' is not a valid number.")

    # Cross-field & baseline sanity checks
    if supply_val is not None and usage_val is not None and supply_val > 0 and usage_val > 0:
        ratio = usage_val / supply_val
        if ratio > 1.75:
            warnings.append(
                f"Consumption is {ratio * 100:.0f}% of supply — possible leak or meter fault."
            )
        elif ratio < 0.25:
            warnings.append(
                f"Consumption is only {ratio * 100:.0f}% of supply — check for missing meter read."
            )

    if zone_baselines and zone_id in zone_baselines and usage_val is not None and usage_val > 0:
        base = zone_baselines[zone_id]
        if base > 0:
            if usage_val > base * 1.65:
                warnings.append(
                    f"Spike detected: {usage_val:.1f} kL is >65% above zone average ({base:.1f} kL)."
                )
            elif usage_val < base * 0.45:
                warnings.append(
                    f"Drop detected: {usage_val:.1f} kL is <45% of zone average ({base:.1f} kL)."
                )

    if parsed_date and zone_id and existing_pairs and (parsed_date, zone_id) in existing_pairs:
        warnings.append("Existing entry for this zone & date will be updated.")

    cleaned = None
    if not errors and parsed_date is not None and supply_val is not None and usage_val is not None:
        cleaned = {
            "date": parsed_date,
            "zone_id": zone_id,
            "supply_kl": round(supply_val, 2),
            "consumption_kl": round(usage_val, 2),
            "note": note,
            "operator": operator,
            "quality_status": "flagged" if warnings else "ok",
            "quality_note": " | ".join(warnings) if warnings else "",
        }

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "cleaned": cleaned,
    }


def linear_slope(values: list[float]) -> float:
    """Compute simple ordinary least squares slope (change per step)."""
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = mean(values)
    num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
    den = sum((i - x_mean) ** 2 for i in range(n))
    return num / den if den > 0 else 0.0


def confidence_label(history_days: int, completeness_pct: float) -> dict[str, Any]:
    """Grade estimate reliability based on history length and missing data."""
    if history_days >= 14 and completeness_pct >= 88:
        return {
            "level": "high",
            "label": "High confidence",
            "reason": f"{history_days} days recorded ({completeness_pct:.0f}% complete).",
        }
    if history_days >= 7 and completeness_pct >= 65:
        return {
            "level": "moderate",
            "label": "Moderate confidence",
            "reason": f"{history_days} days recorded — watch for seasonal shifts.",
        }
    return {
        "level": "low",
        "label": "Early estimate",
        "reason": f"Only {history_days} days recorded ({completeness_pct:.0f}% complete). Confirm in the field.",
    }


def analyze_zone(
    zone: dict[str, Any],
    readings: list[dict[str, Any]],
    expected_days: int,
    reference_date: str,
    demand_multiplier: float = 1.0,
    supply_multiplier: float = 1.0,
) -> dict[str, Any]:
    """Produce risk score, forecast, trend, and plain-English explanation for one zone."""
    sorted_rows = sorted(readings, key=lambda r: r["date"])
    history_days = len(sorted_rows)
    completeness_pct = min(100.0, (history_days / max(1, expected_days)) * 100.0)
    conf = confidence_label(history_days, completeness_pct)

    if not sorted_rows:
        return {
            **zone,
            "history_days": 0,
            "completeness_pct": 0.0,
            "confidence": conf,
            "latest_date": None,
            "latest_supply": 0.0,
            "latest_usage": 0.0,
            "net_balance": 0.0,
            "usage_ratio_pct": 0.0,
            "avg_supply": 0.0,
            "avg_usage": 0.0,
            "peak_usage": 0.0,
            "peak_date": None,
            "trend_pct": 0.0,
            "slope_per_day": 0.0,
            "forecast_3d_usage": 0.0,
            "forecast_5d_usage": 0.0,
            "forecast_3d_series": [],
            "forecast_5d_series": [],
            "days_until_shortage": None,
            "shortage_probability_pct": 0,
            "predicted_status_3d": "balanced",
            "predicted_status_5d": "balanced",
            "prediction_note": "Add readings to predict shortages.",
            "anomaly_flag": False,
            "anomaly_score": 0.0,
            "risk_score": 0,
            "risk_level": "no_data",
            "risk_label": "No Data",
            "reason": "No daily readings recorded yet. Add data to enable early warnings.",
            "flagged_records": 0,
        }

    supplies = [r["supply_kl"] * supply_multiplier for r in sorted_rows]
    usages = [r["consumption_kl"] * demand_multiplier for r in sorted_rows]

    latest = sorted_rows[-1]
    latest_supply = supplies[-1]
    latest_usage = usages[-1]
    net_balance = latest_supply - latest_usage
    usage_ratio_pct = (latest_usage / latest_supply * 100.0) if latest_supply > 0 else 200.0

    recent_slice = usages[-5:] if len(usages) >= 5 else usages
    recent_supply_slice = supplies[-5:] if len(supplies) >= 5 else supplies
    prior_slice = usages[-10:-5] if len(usages) >= 10 else usages[: max(1, len(usages) // 2)]

    recent_avg = mean(recent_slice)
    prior_avg = mean(prior_slice) if prior_slice else recent_avg
    trend_pct = ((recent_avg - prior_avg) / prior_avg * 100.0) if prior_avg > 0 else 0.0

    slope_window = usages[-7:] if len(usages) >= 7 else usages
    slope = linear_slope(slope_window)
    # Dampen extreme slope for realistic 5-day projection
    damped_slope = max(-6.0, min(6.0, slope * 0.72))

    ref_d = date.fromisoformat(reference_date)
    avg_recent_sup = mean(recent_supply_slice)
    forecast_5d_series = []
    days_until_shortage: int | None = 0 if latest_usage >= latest_supply else None

    for step in (1, 2, 3, 4, 5):
        proj_usage = max(0.0, recent_avg + damped_slope * step)
        proj_sup = avg_recent_sup
        ratio = (proj_usage / proj_sup * 100.0) if proj_sup > 0 else 200.0
        if ratio >= 100:
            p_status = "critical"
        elif ratio >= 90 or (zone.get("priority") == "essential" and ratio >= 86):
            p_status = "watch"
        else:
            p_status = "balanced"

        if days_until_shortage is None and proj_usage >= proj_sup:
            days_until_shortage = step

        forecast_5d_series.append(
            {
                "day": step,
                "date": (ref_d + timedelta(days=step)).isoformat(),
                "projected_usage_kl": round(proj_usage, 1),
                "projected_supply_kl": round(proj_sup, 1),
                "projected_gap_kl": round(proj_sup - proj_usage, 1),
                "usage_ratio_pct": round(ratio, 1),
                "status": p_status,
            }
        )

    forecast_series = forecast_5d_series[:3]
    forecast_3d_usage = forecast_5d_series[2]["projected_usage_kl"]
    forecast_5d_usage = forecast_5d_series[4]["projected_usage_kl"]
    projected_gap = avg_recent_sup - forecast_3d_usage
    predicted_status_3d = forecast_5d_series[2]["status"]
    predicted_status_5d = forecast_5d_series[4]["status"]

    if days_until_shortage == 0:
        prediction_note = f"Short right now ({abs(net_balance):.1f} kL over supply). Expected to reach {forecast_5d_usage:.0f} kL in 5 days."
    elif days_until_shortage is not None:
        prediction_note = f"Likely to hit shortage in ~{days_until_shortage} day{'s' if days_until_shortage > 1 else ''} if trend continues."
    elif predicted_status_5d == "watch":
        prediction_note = f"Getting tight — projected at {forecast_5d_series[4]['usage_ratio_pct']:.0f}% of supply in 5 days."
    else:
        prediction_note = "Expected to stay safely within supply for the next 5 days."

    # Peak day
    peak_idx = max(range(len(sorted_rows)), key=lambda i: usages[i])
    peak_usage = usages[peak_idx]
    peak_date = sorted_rows[peak_idx]["date"]

    # Anomaly detection (z-score against earlier baseline)
    anomaly_flag = False
    anomaly_score = 0.0
    if len(usages) >= 6:
        baseline_vals = usages[:-1]
        base_mean = mean(baseline_vals)
        base_std = pstdev(baseline_vals)
        if base_std > 0.5:
            z = (latest_usage - base_mean) / base_std
            anomaly_score = round(z, 2)
            anomaly_flag = abs(z) >= 2.1

    # Transparent weighted risk score (0 - 100)
    score = 0.0
    # 1. Current supply-demand pressure (max 48 pts)
    if usage_ratio_pct >= 100:
        score += min(48, 30 + (usage_ratio_pct - 100) * 1.1)
    elif usage_ratio_pct >= 90:
        score += 18 + (usage_ratio_pct - 90) * 1.2
    elif usage_ratio_pct >= 80:
        score += (usage_ratio_pct - 80) * 1.4

    # 2. Upward demand trend (max 22 pts)
    if trend_pct > 0:
        score += min(22, trend_pct * 1.15)

    # 3. 3-day projected shortfall (max 18 pts)
    if projected_gap < 0:
        score += min(18, abs(projected_gap) * 1.25)
    elif projected_gap < 6:
        score += 6

    # 4. Priority sensitivity (essential services get earlier heads-up)
    if zone.get("priority") == "essential" and usage_ratio_pct >= 88:
        score += 14
    elif zone.get("priority") == "high" and usage_ratio_pct >= 95:
        score += 6

    # 5. Sudden anomaly bump
    if anomaly_flag and anomaly_score > 0:
        score += 8

    risk_score = int(round(max(0, min(100, score))))

    if risk_score >= 55:
        risk_level = "critical"
        risk_label = "Shortage Risk"
    elif risk_score >= 28:
        risk_level = "watch"
        risk_label = "Watch"
    else:
        risk_level = "balanced"
        risk_label = "Balanced"

    # Build plain-English reason
    parts: list[str] = []
    if net_balance < 0:
        parts.append(
            f"Using {abs(net_balance):.1f} kL more than daily supply ({usage_ratio_pct:.0f}% of supply)."
        )
    elif usage_ratio_pct >= 92:
        parts.append(
            f"Very tight margin — only {net_balance:.1f} kL spare ({usage_ratio_pct:.0f}% used)."
        )
    else:
        parts.append(
            f"Healthy buffer of {net_balance:.1f} kL ({usage_ratio_pct:.0f}% of supply used)."
        )

    if trend_pct >= 8:
        parts.append(f"Demand rose {trend_pct:.0f}% over the last 5 days.")
    elif trend_pct <= -8:
        parts.append(f"Demand eased {abs(trend_pct):.0f}% recently.")

    if zone.get("priority") == "essential" and usage_ratio_pct >= 88:
        parts.append("Essential service priority keeps this zone on early watch.")

    if anomaly_flag and anomaly_score > 0:
        parts.append("Unusual spike vs recent baseline — check meters or leaks.")

    if projected_gap < -1 and risk_level != "balanced":
        parts.append(f"3-day projection points to ~{abs(projected_gap):.1f} kL daily shortfall.")

    flagged_records = sum(1 for r in sorted_rows if r.get("quality_status") == "flagged")

    return {
        **zone,
        "history_days": history_days,
        "completeness_pct": round(completeness_pct, 1),
        "confidence": conf,
        "latest_date": latest["date"],
        "latest_supply": round(latest_supply, 1),
        "latest_usage": round(latest_usage, 1),
        "net_balance": round(net_balance, 1),
        "usage_ratio_pct": round(usage_ratio_pct, 1),
        "avg_supply": round(mean(supplies), 1),
        "avg_usage": round(mean(usages), 1),
        "peak_usage": round(peak_usage, 1),
        "peak_date": peak_date,
        "trend_pct": round(trend_pct, 1),
        "slope_per_day": round(slope, 2),
        "forecast_3d_usage": round(forecast_3d_usage, 1),
        "forecast_5d_usage": round(forecast_5d_usage, 1),
        "projected_3d_gap": round(projected_gap, 1),
        "forecast_3d_series": forecast_series,
        "forecast_5d_series": forecast_5d_series,
        "days_until_shortage": days_until_shortage,
        "shortage_probability_pct": min(99, max(5, risk_score)),
        "predicted_status_3d": predicted_status_3d,
        "predicted_status_5d": predicted_status_5d,
        "prediction_note": prediction_note,
        "anomaly_flag": anomaly_flag,
        "anomaly_score": anomaly_score,
        "risk_score": risk_score,
        "risk_level": risk_level,
        "risk_label": risk_label,
        "reason": " ".join(parts),
        "flagged_records": flagged_records,
    }


def build_allocation_plan(
    zone_summaries: list[dict[str, Any]],
    total_available_kl: float | None = None,
    protect_essential: bool = True,
) -> dict[str, Any]:
    """Generate a transparent, reviewable supply allocation suggestion.

    Balances zones from surplus to deficit while respecting priority floors.
    Returns suggested_kl, delta_kl, priority explanation, and before/after gaps.
    """
    active = [z for z in zone_summaries if z.get("history_days", 0) > 0]
    if not active:
        return {
            "total_available_kl": 0.0,
            "current_total_supply_kl": 0.0,
            "total_demand_kl": 0.0,
            "before_deficit_kl": 0.0,
            "after_deficit_kl": 0.0,
            "gap_closed_kl": 0.0,
            "items": [],
        }

    current_supply_total = sum(z["latest_supply"] for z in active)
    pool = current_supply_total if total_available_kl is None else max(0.0, float(total_available_kl))

    # Target need = slightly above recent demand (with 5% safety cushion for essential)
    needs: dict[str, float] = {}
    floors: dict[str, float] = {}
    for z in active:
        zid = z["zone_id"]
        prio = z.get("priority", "standard")
        base_need = max(z["latest_usage"], z["forecast_3d_usage"] * 0.98)
        cushion = 1.07 if (prio == "essential" and protect_essential) else 1.03
        needs[zid] = round(base_need * cushion, 1)
        min_ratio = PRIORITY_MIN_RATIO.get(prio, 0.8)
        if not protect_essential and prio == "essential":
            min_ratio = 0.85
        floors[zid] = round(base_need * min_ratio, 1)

    total_need = sum(needs.values())
    total_floor = sum(floors.values())

    # Allocate in two transparent passes:
    # Pass 1: Cover priority floors (scaled proportionally if pool < total_floor)
    allocations: dict[str, float] = {}
    if pool <= total_floor:
        scale = pool / total_floor if total_floor > 0 else 0
        for z in active:
            allocations[z["zone_id"]] = round(floors[z["zone_id"]] * scale, 1)
    else:
        for z in active:
            allocations[z["zone_id"]] = floors[z["zone_id"]]
        remaining = pool - total_floor

        # Pass 2: Distribute remaining water toward full need, weighted by priority
        deficits = {z["zone_id"]: max(0.0, needs[z["zone_id"]] - allocations[z["zone_id"]]) for z in active}
        weight_sum = sum(
            deficits[z["zone_id"]] * PRIORITY_WEIGHTS.get(z.get("priority", "standard"), 1.0)
            for z in active
        )

        if remaining >= sum(deficits.values()):
            # Enough to cover all needs + distribute extra buffer proportionally to baseline
            for z in active:
                zid = z["zone_id"]
                allocations[zid] = needs[zid]
            extra = remaining - sum(deficits.values())
            for z in active:
                zid = z["zone_id"]
                share = (needs[zid] / total_need) if total_need > 0 else (1 / len(active))
                allocations[zid] += extra * share
        elif weight_sum > 0:
            for z in active:
                zid = z["zone_id"]
                w = deficits[zid] * PRIORITY_WEIGHTS.get(z.get("priority", "standard"), 1.0)
                allocations[zid] += remaining * (w / weight_sum)

    # Round cleanly while preserving exact pool sum on largest surplus zone
    rounded = {zid: round(val, 1) for zid, val in allocations.items()}
    diff = round(pool - sum(rounded.values()), 1)
    if abs(diff) >= 0.1 and active:
        top_zone = max(active, key=lambda z: rounded[z["zone_id"]])["zone_id"]
        rounded[top_zone] = round(max(0.0, rounded[top_zone] + diff), 1)

    items = []
    before_deficit = 0.0
    after_deficit = 0.0

    for z in sorted(active, key=lambda x: (-x["risk_score"], x["name"])):
        zid = z["zone_id"]
        cur_sup = z["latest_supply"]
        cur_use = z["latest_usage"]
        sug_sup = rounded[zid]
        delta = round(sug_sup - cur_sup, 1)

        cur_gap = max(0.0, cur_use - cur_sup)
        new_gap = max(0.0, cur_use - sug_sup)
        before_deficit += cur_gap
        after_deficit += new_gap

        if delta >= 3.0:
            action = "Increase"
            rationale = (
                f"Prioritize +{delta:.1f} kL to protect {z['priority']} service & cover rising demand."
                if z["priority"] in ("essential", "high")
                else f"Add +{delta:.1f} kL to clear the projected shortfall."
            )
        elif delta <= -3.0:
            action = "Trim"
            rationale = f"Has spare buffer; shift {abs(delta):.1f} kL to higher-risk zones."
        else:
            action = "Hold"
            rationale = "Current allocation is close to balanced target."

        items.append(
            {
                "zone_id": zid,
                "name": z["name"],
                "category": z["category"],
                "priority": z["priority"],
                "risk_level": z["risk_level"],
                "risk_score": z["risk_score"],
                "current_supply_kl": round(cur_sup, 1),
                "current_usage_kl": round(cur_use, 1),
                "target_need_kl": needs[zid],
                "floor_kl": floors[zid],
                "suggested_supply_kl": sug_sup,
                "delta_kl": delta,
                "action": action,
                "rationale": rationale,
                "before_coverage_pct": round((cur_sup / cur_use * 100.0) if cur_use > 0 else 100.0, 1),
                "after_coverage_pct": round((sug_sup / cur_use * 100.0) if cur_use > 0 else 100.0, 1),
            }
        )

    return {
        "total_available_kl": round(pool, 1),
        "current_total_supply_kl": round(current_supply_total, 1),
        "total_demand_kl": round(sum(z["latest_usage"] for z in active), 1),
        "total_target_need_kl": round(total_need, 1),
        "before_deficit_kl": round(before_deficit, 1),
        "after_deficit_kl": round(after_deficit, 1),
        "gap_closed_kl": round(max(0.0, before_deficit - after_deficit), 1),
        "protect_essential": protect_essential,
        "items": items,
    }
