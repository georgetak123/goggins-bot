import logging
from datetime import date, timedelta
from typing import Optional
from bot import db

logger = logging.getLogger(__name__)


def current_streak() -> int:
    today = date.today()
    start = today - timedelta(days=365)
    logs = db.get_daily_logs(start, today)
    log_map = {log["date"]: log for log in logs}

    streak = 0
    current = today
    while True:
        log = log_map.get(str(current))
        if log and log.get("vitamins") and log.get("creatine"):
            streak += 1
            current -= timedelta(days=1)
        else:
            break
    return streak


def last_n_days_summary(n: int) -> dict:
    end = date.today()
    start = end - timedelta(days=n - 1)
    logs = db.get_daily_logs(start, end)

    protein_vals = [l.get("protein_grams") or 0 for l in logs]
    calorie_vals = [l.get("total_calories") or 0 for l in logs]
    water_vals = [l.get("water_oz") or 0 for l in logs]
    sleep_vals = [l["sleep_score"] for l in logs if l.get("sleep_score")]
    energy_vals = [l["energy_score"] for l in logs if l.get("energy_score")]
    mood_vals = [l["mood_score"] for l in logs if l.get("mood_score")]
    alcohol_days = sum(1 for l in logs if (l.get("alcohol_drinks") or 0) > 0)
    supplement_days = sum(1 for l in logs if l.get("vitamins") and l.get("creatine"))

    return {
        "days": n,
        "days_logged": len(logs),
        "avg_protein": sum(protein_vals) / n if n else 0,
        "avg_calories": sum(calorie_vals) / n if n else 0,
        "avg_water": sum(water_vals) / n if n else 0,
        "avg_sleep": sum(sleep_vals) / len(sleep_vals) if sleep_vals else 0,
        "avg_energy": sum(energy_vals) / len(energy_vals) if energy_vals else 0,
        "avg_mood": sum(mood_vals) / len(mood_vals) if mood_vals else 0,
        "alcohol_days": alcohol_days,
        "supplement_days": supplement_days,
        "total_protein": sum(protein_vals),
        "total_calories": sum(calorie_vals),
    }


def calisthenics_totals(start: date, end: date) -> dict[str, int]:
    entries = db.get_calisthenics_in_range(start, end)
    totals: dict[str, int] = {}
    for e in entries:
        ex = e.get("exercise", "unknown")
        totals[ex] = totals.get(ex, 0) + (e.get("reps") or 0)
    return totals


def total_gym_volume(start: date, end: date) -> float:
    sets = db.get_gym_sets_in_range(start, end)
    return sum((s.get("weight_lbs") or 0) * (s.get("reps") or 0) for s in sets)


def prs_this_week() -> list[dict]:
    end = date.today()
    start = end - timedelta(days=6)
    return db.get_prs_achieved_in_range(start, end)


def habit_consistency(metric: str, days: int) -> float:
    end = date.today()
    start = end - timedelta(days=days - 1)
    logs = db.get_daily_logs(start, end)
    if not logs:
        return 0.0
    hit = sum(1 for l in logs if l.get(metric))
    return round(hit / days * 100, 1)


def alcohol_days_last_7() -> int:
    return last_n_days_summary(7)["alcohol_days"]


def sleep_trend(days: int) -> list[Optional[int]]:
    end = date.today()
    start = end - timedelta(days=days - 1)
    logs = db.get_daily_logs(start, end)
    log_map = {l["date"]: l for l in logs}
    result = []
    for i in range(days):
        d = str(start + timedelta(days=i))
        log = log_map.get(d)
        result.append(log.get("sleep_score") if log else None)
    return result


def last_7_day_pattern() -> list[dict]:
    end = date.today()
    start = end - timedelta(days=6)
    logs = db.get_daily_logs(start, end)
    log_map = {l["date"]: l for l in logs}
    result = []
    for i in range(7):
        d = start + timedelta(days=i)
        log = log_map.get(str(d)) or {}
        result.append({
            "date": str(d),
            "vitamins": bool(log.get("vitamins")),
            "creatine": bool(log.get("creatine")),
            "hit": bool(log.get("vitamins") and log.get("creatine")),
        })
    return result


def detect_correlations() -> str:
    summary_14 = last_n_days_summary(14)
    end = date.today()
    start = end - timedelta(days=13)
    logs = db.get_daily_logs(start, end)

    alcohol_next_energy = []
    for log in logs:
        if (log.get("alcohol_drinks") or 0) > 0:
            next_log = next((l for l in logs if l["date"] > log["date"]), None)
            if next_log and next_log.get("energy_score"):
                alcohol_next_energy.append(next_log["energy_score"])

    if len(alcohol_next_energy) >= 3:
        avg_next = sum(alcohol_next_energy) / len(alcohol_next_energy)
        overall = summary_14["avg_energy"]
        if overall > 0 and abs(avg_next - overall) >= 1.5:
            direction = "lower" if avg_next < overall else "higher"
            return f"energy averages {abs(avg_next - overall):.1f} points {direction} the day after alcohol"
    return ""


def week_summary_text(n: int = 7) -> str:
    end = date.today()
    start = end - timedelta(days=n - 1)
    summary = last_n_days_summary(n)
    cals_totals = calisthenics_totals(start, end)
    volume = total_gym_volume(start, end)
    prs = prs_this_week()
    cardio = db.get_cardio_in_range(start, end)

    lines = [
        f"streak: {current_streak()} days",
        f"protein avg: {summary['avg_protein']:.0f}g/day | calories avg: {summary['avg_calories']:.0f}/day",
        f"water avg: {summary['avg_water']:.0f}oz/day | sleep avg: {summary['avg_sleep']:.1f}/10",
        f"supplement days: {summary['supplement_days']}/{n} | alcohol days: {summary['alcohol_days']}/{n}",
        f"gym volume: {volume:,.0f} lbs total",
    ]
    if cals_totals:
        cals_str = ", ".join(f"{ex}: {reps}" for ex, reps in sorted(cals_totals.items()))
        lines.append(f"calisthenics: {cals_str}")
    if prs:
        pr_str = ", ".join(f"{p['exercise']} {p['weight_lbs']}x{p['reps']}" for p in prs)
        lines.append(f"PRs: {pr_str}")
    if cardio:
        total_mins = sum(c.get("duration_mins") or 0 for c in cardio)
        lines.append(f"cardio: {len(cardio)} sessions, {total_mins} mins total")

    return "\n".join(lines)
