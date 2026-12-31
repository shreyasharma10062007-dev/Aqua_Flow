"""Aqua Assistant — Interactive Gemini-powered water helper with live data context.

Reads GEMINI_API_KEY and GEMINI_MODEL from environment variables or project `.env`.
Supports true multi-turn Gemini conversations and falls back cleanly to a smart,
question-aware local responder only if offline or if Gemini is unreachable.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"

DEFAULT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.8-flash",
    "gemini-flash-latest",
]


def _load_env_file() -> None:
    if not ENV_PATH.exists():
        return
    for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _build_context(dashboard: dict[str, Any]) -> str:
    k = dashboard["kpis"]
    lines = [
        f"Date: {dashboard['reference_date']}",
        f"Total supplied today: {k['total_supply_kl']} kL | Total used today: {k['total_usage_kl']} kL | Total shortage gap: {k['total_deficit_kl']} kL",
        f"Shortage areas: {k['critical_count']} | Warning areas: {k['watch_count']} | Normal areas: {k['balanced_count']}",
        "",
        "Live area details & 5-day predictions:",
    ]
    for z in dashboard["zones"]:
        eta = (
            "SHORT RIGHT NOW"
            if z.get("days_until_shortage") == 0
            else f"predicted shortage in ~{z['days_until_shortage']} days"
            if z.get("days_until_shortage") is not None
            else "safe for 5+ days"
        )
        lines.append(
            f"- {z['name']} ({z['category']}, priority={z['priority']}, population={z['population']}): "
            f"supplied={z['latest_supply']} kL, used={z['latest_usage']} kL ({z['usage_ratio_pct']}%), "
            f"balance={z['net_balance']:+.1f} kL, 5d trend={z['trend_pct']:+.1f}%, "
            f"3d forecast={z['forecast_3d_usage']} kL, 5d forecast={z['forecast_5d_usage']} kL ({eta}). "
            f"Notes: {z.get('notes', '')} | Analysis: {z['reason']}"
        )

    open_alerts = [a for a in dashboard.get("alerts", []) if a["status"] != "resolved"]
    if open_alerts:
        lines.append("")
        lines.append("Active alerts:")
        for a in open_alerts[:6]:
            lines.append(f"- [{a['severity'].upper()}] {a['zone_name']}: {a['title']} — {a['message']}")

    alloc = dashboard.get("allocation", {})
    if alloc.get("items"):
        lines.append("")
        lines.append(
            f"Smart allocation recommendation (reduces total shortage from {alloc['before_deficit_kl']} kL to {alloc['after_deficit_kl']} kL):"
        )
        for it in alloc["items"]:
            lines.append(
                f"- {it['name']} ({it['priority']}): {it['current_supply_kl']} -> {it['suggested_supply_kl']} kL ({it['delta_kl']:+.1f} kL, {it['action']})"
            )

    return "\n".join(lines)


def _local_fallback(question: str, dashboard: dict[str, Any]) -> str:
    """Question-aware offline responder used only when Gemini cannot be reached."""
    q = question.lower().strip()
    zones = dashboard["zones"]
    k = dashboard["kpis"]
    critical = [z for z in zones if z["risk_level"] == "critical"]
    watch = [z for z in zones if z["risk_level"] == "watch"]
    alloc = dashboard.get("allocation", {})

    # Check greetings
    if q in ("hi", "hello", "hey", "hii", "help", "what can you do"):
        return (
            "Hi! I'm **Aqua**. I can answer questions about any area (**North Hostel**, **Civil Hospital**, "
            "**Market Square**, **Shastri Nagar**, **East Colony**, **Green Park**), explain active shortage alerts, "
            "forecast the next 5 days, recommend fair water splits, or share water-saving tips."
        )

    # Check if user asked about a specific area
    matched = [z for z in zones if z["name"].lower() in q or z["zone_id"].replace("-", " ") in q or (z.get("short_name", "").lower() in q and len(z.get("short_name", "")) > 4)]
    if matched:
        lines = []
        for z in matched:
            status = "Shortage" if z["risk_level"] == "critical" else "Warning" if z["risk_level"] == "watch" else "Normal"
            gap_txt = f"{abs(z['net_balance']):.1f} kL short" if z["net_balance"] < 0 else f"{z['net_balance']:.1f} kL spare"
            lines.append(
                f"**{z['name']} ({status} · {z['priority'].title()} priority):**\n"
                f"• Supplied today: **{z['latest_supply']:.0f} kL** | Used: **{z['latest_usage']:.0f} kL** ({z['usage_ratio_pct']:.0f}% — {gap_txt})\n"
                f"• 5-day trend: **{z['trend_pct']:+.1f}%** | 5-day forecast: **{z['forecast_5d_usage']:.0f} kL/day**\n"
                f"• {z['prediction_note']}"
            )
        return "\n\n".join(lines)

    if any(w in q for w in ("save", "saving", "tip", "reduce", "waste", "conserve")):
        return (
            "**Water-saving suggestions for today:**\n"
            f"• **Priority check:** Inspect float valves and overhead tanks in {', '.join(z['name'] for z in critical) or 'high-use areas'}.\n"
            "• **Green Park:** Pause one irrigation cycle or shift watering before 7 AM to save ~15–20 kL/day.\n"
            "• **Market Square:** Fix dripping shop taps and use spray nozzles instead of open hoses.\n"
            "• **Leak check:** Compare 2 AM–4 AM meter readings across lines to catch hidden leaks early."
        )

    if any(w in q for w in ("allocat", "plan", "send", "share", "distribut", "how much", "split", "fair")):
        lines = [
            f"**Smart allocation plan** (shortage drops from **{alloc.get('before_deficit_kl', 0)} kL** to **{alloc.get('after_deficit_kl', 0)} kL**):"
        ]
        for it in alloc.get("items", []):
            verb = "Add" if it["delta_kl"] > 0 else "Trim" if it["delta_kl"] < 0 else "Keep"
            lines.append(f"• **{it['name']}:** {verb} {abs(it['delta_kl']):.0f} kL ({it['current_supply_kl']:.0f} → {it['suggested_supply_kl']:.0f} kL)")
        return "\n".join(lines)

    if any(w in q for w in ("predict", "forecast", "next", "future", "soon", "tomorrow", "week", "5 day")):
        lines = ["**5-Day Shortage Forecast:**"]
        for z in zones:
            if z.get("days_until_shortage") == 0:
                lines.append(f"• **{z['name']}** — Short now; projected **{z['forecast_5d_usage']:.0f} kL/day** in 5 days.")
            elif z.get("days_until_shortage") is not None:
                lines.append(f"• **{z['name']}** — Likely shortage in **~{z['days_until_shortage']} day(s)**.")
        return "\n".join(lines)

    if any(w in q for w in ("total", "summary", "overview", "status", "today")):
        return (
            f"**Today's summary:** {k['total_supply_kl']:.0f} kL supplied vs {k['total_usage_kl']:.0f} kL used "
            f"({k['critical_count']} shortage, {k['watch_count']} warning, {k['balanced_count']} normal). "
            f"Total shortage gap across deficit areas is **{k['total_deficit_kl']:.1f} kL**."
        )

    # Default alert explanation
    if critical:
        items = [f"• **{z['name']}:** Using {z['latest_usage']:.0f} kL of {z['latest_supply']:.0f} kL ({z['usage_ratio_pct']:.0f}%). {z['prediction_note']}" for z in critical]
        return "**Active shortage alerts:**\n" + "\n".join(items)
    return "All areas look balanced right now. Ask me about any specific area, 5-day predictions, or water-saving tips."


def _call_gemini(
    question: str,
    system_text: str,
    api_key: str,
    preferred_model: str,
    history: list[dict[str, str]] | None = None,
) -> tuple[str, str]:
    models_to_try = [preferred_model, *FALLBACK_MODELS]
    seen: set[str] = set()

    # Build true multi-turn Gemini contents array
    contents: list[dict[str, Any]] = []
    if history:
        for turn in history[-8:]:
            text = str(turn.get("text", "")).strip()
            if not text:
                continue
            role = "user" if turn.get("role") == "user" else "model"
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": question.strip()}]})

    payload = {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.65,
            "maxOutputTokens": 480,
        },
    }
    data = json.dumps(payload).encode("utf-8")

    last_err: Exception | None = None
    for model in models_to_try:
        if not model or model in seen:
            continue
        seen.add(model)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                candidates = body.get("candidates") or []
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if text:
                        return text, model
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (401, 403):
                break
            continue
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Gemini API error: {last_err}")


def ask_aqua(
    question: str,
    dashboard: dict[str, Any],
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    _load_env_file()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    preferred_model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL

    context = _build_context(dashboard)
    system_prompt = (
        "You are Aqua, an interactive, friendly water-planning assistant inside AquaFlow. "
        "Directly answer the user's EXACT question using the live water data below. Never repeat "
        "a generic canned summary when asked something specific — respond naturally like a helpful "
        "human teammate. Keep replies concise, clear, and easy to scan (use short bullet points with "
        "bold highlights when helpful). Cite real numbers from the live data, explain shortage alerts "
        "plainly, give practical water-saving tips when asked, and gently suggest confirming changes "
        "with field checks.\n\n"
        f"LIVE WATER DATA:\n{context}"
    )

    if api_key:
        try:
            reply, used_model = _call_gemini(question, system_prompt, api_key, preferred_model, history=history)
            return {"reply": reply, "source": "gemini", "model": used_model}
        except Exception as exc:
            return {
                "reply": _local_fallback(question, dashboard),
                "source": "local",
                "note": str(exc)[:140],
            }

    return {"reply": _local_fallback(question, dashboard), "source": "local", "note": "No API key configured."}
