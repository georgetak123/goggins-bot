import logging
from datetime import date, timedelta
from typing import Optional
import anthropic
import config
from bot import db, analytics
from bot import persona as persona_module

logger = logging.getLogger(__name__)

_async_client: Optional[anthropic.AsyncAnthropic] = None


def get_async_client() -> anthropic.AsyncAnthropic:
    global _async_client
    if _async_client is None:
        _async_client = anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)
    return _async_client


async def call_claude(
    system: str,
    user_content: str,
    max_tokens: int = 200,
    model: str = config.MODEL_CONVERSATION,
) -> str:
    try:
        response = await get_async_client().messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user_content}],
        )
        return response.content[0].text
    except Exception as e:
        logger.error(f"Claude API call failed: {e}")
        raise


def build_context_string(today: date, full: bool = False) -> str:
    daily = db.get_daily_log(today) or {}
    food_entries = db.get_food_log_today(today)
    cal_entries = db.get_calisthenics_today(today)
    bot_state = db.get_bot_state()
    goals = db.get_goals()
    streak = analytics.current_streak()
    recent_msgs = db.get_recent_messages_sent(5)

    cal_totals: dict[str, int] = {}
    for entry in cal_entries:
        ex = entry.get("exercise", "?")
        cal_totals[ex] = cal_totals.get(ex, 0) + (entry.get("reps") or 0)

    lines = [
        f"USER: {config.USER_NAME}",
        f"DATE: {today}",
        "",
        "TODAY:",
        f"  vitamins: {'yes' if daily.get('vitamins') else 'no'}",
        f"  creatine: {'yes' if daily.get('creatine') else 'no'}",
        f"  fish oil: {'yes' if daily.get('fish_oil') else 'no'}",
        f"  water: {daily.get('water_oz', 0) or 0}oz",
        f"  protein: {daily.get('protein_grams', 0) or 0:.0f}g | calories: {daily.get('total_calories', 0) or 0} | carbs: {daily.get('carbs_grams', 0) or 0:.0f}g | fat: {daily.get('fats_grams', 0) or 0:.0f}g",
        f"  caffeine: {daily.get('caffeine_mg', 0) or 0}mg | cutoff: {daily.get('caffeine_cutoff_time') or 'not set'}",
        f"  first meal: {daily.get('first_meal_time') or 'not logged'} | last meal: {daily.get('last_meal_time') or 'not logged'}",
        f"  sleep: {daily.get('sleep_score') or 'not logged'}/10",
        f"  energy: {daily.get('energy_score') or 'not logged'}/10 | mood: {daily.get('mood_score') or 'not logged'}/10 | soreness: {daily.get('soreness_score') or 'not logged'}/10",
        f"  bodyweight: {daily.get('bodyweight_lbs') or 'not logged'} lbs",
        "",
        "HABITS TODAY:",
        f"  made bed: {'yes' if daily.get('made_bed') else 'no'}",
        f"  brushed teeth (morning): {'yes' if daily.get('brushed_teeth_morning') else 'no'}",
        f"  brushed teeth (night): {'yes' if daily.get('brushed_teeth_night') else 'no'}",
        f"  cold shower: {'yes' if daily.get('cold_shower') else 'no'}",
        f"  sauna: {'yes' if daily.get('sauna') else 'no'}",
        f"  stretched: {'yes' if daily.get('stretched') else 'no'}",
        f"  kept word to self: {'yes' if daily.get('kept_word_to_self') else 'no'}",
        f"  sunlight: {daily.get('sunlight_minutes', 0) or 0} min",
        f"  meditation: {daily.get('meditation_minutes', 0) or 0} min",
        f"  reading: {daily.get('reading_minutes', 0) or 0} min",
        f"  screen time: {daily.get('screen_time_hours', 0) or 0}h",
        f"  alcohol: {daily.get('alcohol_drinks', 0) or 0} drinks ({daily.get('alcohol_type') or 'none'})",
        "",
        "CALISTHENICS TODAY:",
    ]

    if cal_totals:
        for ex, total in sorted(cal_totals.items()):
            lines.append(f"  {ex}: {total} reps")
    else:
        lines.append("  none logged")

    lines.extend(["", f"FOOD LOG ({len(food_entries)} entries):"])
    for f in food_entries:
        lines.append(
            f"  {f.get('description', '?')}: ~{f.get('estimated_calories') or '?'}cal, "
            f"{f.get('estimated_protein_grams') or '?'}g protein"
        )

    lines.extend([
        "",
        f"STREAK: {streak} consecutive days (vitamins + creatine both logged)",
    ])

    seven_days_ago = today - timedelta(days=6)
    week_logs = db.get_daily_logs(seven_days_ago, today)
    week_log_map = {l["date"]: l for l in week_logs}
    pattern_parts = []
    for i in range(7):
        d = str(seven_days_ago + timedelta(days=i))
        wl = week_log_map.get(d) or {}
        pattern_parts.append("✓" if (wl.get("vitamins") and wl.get("creatine")) else "✗")
    consecutive_misses = 0
    for i in range(1, 8):
        d = str(today - timedelta(days=i))
        wl = week_log_map.get(d) or {}
        if wl.get("vitamins") and wl.get("creatine"):
            break
        consecutive_misses += 1
    lines.extend([
        f"LAST 7 DAYS (oldest→today): {' '.join(pattern_parts)}",
        f"CONSECUTIVE MISSES (days before today): {consecutive_misses}",
    ])

    if full:
        last7 = analytics.last_n_days_summary(7)
        pattern = analytics.last_7_day_pattern()
        pattern_str = " ".join("✓" if d["hit"] else "✗" for d in pattern)
        correlation = analytics.detect_correlations()

        lines.extend([
            "",
            f"LAST 7 DAYS [{pattern_str}]:",
            f"  protein avg: {last7['avg_protein']:.0f}g/day",
            f"  calories avg: {last7['avg_calories']:.0f}/day",
            f"  water avg: {last7['avg_water']:.0f}oz/day",
            f"  sleep avg: {last7['avg_sleep']:.1f}/10",
            f"  energy avg: {last7['avg_energy']:.1f}/10",
            f"  alcohol days: {last7['alcohol_days']}/7",
            f"  supplement days: {last7['supplement_days']}/7",
        ])

        if correlation:
            lines.append(f"  pattern: {correlation}")

        end = date.today()
        start = end - timedelta(days=6)
        week_volume = analytics.total_gym_volume(start, end)
        week_prs = analytics.prs_this_week()
        cals_week = analytics.calisthenics_totals(start, end)

        lines.extend(["", "THIS WEEK:"])
        if cals_week:
            for ex, reps in sorted(cals_week.items()):
                lines.append(f"  {ex}: {reps} total reps")
        lines.append(f"  gym volume: {week_volume:,.0f} lbs")
        if week_prs:
            lines.append(
                "  PRs: "
                + ", ".join(
                    f"{p['exercise']} {p['weight_lbs']}x{p['reps']}" for p in week_prs
                )
            )

    lines.extend(["", "GOALS:"])
    if goals:
        for g in goals:
            unit = g.get("unit") or ""
            lines.append(f"  {g.get('metric', '?')}: target {g.get('target_value', '?')} {unit}".strip())
    else:
        lines.append("  none set")

    lines.extend(["", "LAST 5 BOT MESSAGES (do not repeat phrasing):"])
    for msg in recent_msgs:
        body_preview = (msg.get("body") or "")[:80].replace("\n", " ")
        lines.append(f"  [{msg.get('sent_at', '')[:10]}]: {body_preview}")

    mode = bot_state.get("current_mode", "idle")
    lines.append(f"\nMODE: {mode}")
    if mode == "gym_active":
        lines.append(f"ACTIVE SESSION: {bot_state.get('active_session_id')}")

    if daily.get("notes"):
        lines.append(f"\nNOTES: {daily['notes']}")

    return "\n".join(lines)


async def generate_reply(
    action_summary: str,
    persona_type: str,
    user_message: Optional[str] = None,
    max_tokens: int = config.MAX_TOKENS_LOG_ACK,
    full_context: bool = False,
) -> str:
    context = build_context_string(date.today(), full=full_context)
    persona = getattr(persona_module, persona_type, persona_module.PERSONA_LOG_ACK)
    system = f"{persona}\n\nUSER CONTEXT:\n{context}"
    content = action_summary
    if user_message:
        content = f'User said: "{user_message}"\n\nWhat just happened: {action_summary}'
    try:
        return await call_claude(system=system, user_content=content, max_tokens=max_tokens)
    except Exception:
        return "logged."


_SCHEDULED_TOKEN_LIMITS: dict[str, int] = {
    "PERSONA_MORNING": config.MAX_TOKENS_MORNING,
    "PERSONA_MIDDAY": config.MAX_TOKENS_MIDDAY,
    "PERSONA_AFTERNOON": config.MAX_TOKENS_AFTERNOON,
    "PERSONA_EVENING": config.MAX_TOKENS_EVENING,
    "PERSONA_WEEKLY_START": config.MAX_TOKENS_WEEKLY_START,
    "PERSONA_WEEKLY_RECAP": config.MAX_TOKENS_WEEKLY_RECAP,
    "PERSONA_MONTHLY_START": config.MAX_TOKENS_MONTHLY_START,
    "PERSONA_MONTHLY_RECAP": config.MAX_TOKENS_MONTHLY_RECAP,
}


async def generate_scheduled_message(persona_type: str, extra_data: str = "") -> str:
    context = build_context_string(date.today(), full=True)
    persona = getattr(persona_module, persona_type, persona_module.PERSONA_MORNING)
    if extra_data:
        context = f"{context}\n\nEXTRA DATA:\n{extra_data}"
    system = f"{persona}\n\nUSER CONTEXT:\n{context}"
    max_tokens = _SCHEDULED_TOKEN_LIMITS.get(persona_type, config.MAX_TOKENS_MORNING)
    try:
        return await call_claude(
            system=system,
            user_content="Generate the scheduled message now.",
            max_tokens=max_tokens,
        )
    except Exception:
        streak = analytics.current_streak()
        return f"check in. day {streak} streak."


async def generate_status_check() -> str:
    context = build_context_string(date.today(), full=True)
    week_summary = analytics.week_summary_text(7)
    full_context = f"{context}\n\nWEEK SUMMARY:\n{week_summary}"
    system = f"{persona_module.PERSONA_STATUS_CHECK}\n\nUSER CONTEXT:\n{full_context}"
    try:
        return await call_claude(
            system=system,
            user_content="Give me a full status check.",
            max_tokens=config.MAX_TOKENS_STATUS,
        )
    except Exception:
        return "can't pull full status right now. check the logs."


async def generate_gym_reply(
    exercise: str,
    weight: float,
    reps: int,
    set_number: int,
    is_pr: bool,
    old_pr_1rm: Optional[float],
    new_1rm: float,
) -> str:
    context = build_context_string(date.today(), full=False)

    if is_pr:
        persona = persona_module.PERSONA_PR_HIT
        if old_pr_1rm:
            action = (
                f"User hit a PR on {exercise}: {weight}lbs x {reps} reps. "
                f"New estimated 1RM: {new_1rm:.0f}lbs. Old 1RM was: {old_pr_1rm:.0f}lbs."
            )
        else:
            action = (
                f"User hit a PR on {exercise}: {weight}lbs x {reps} reps. "
                f"New estimated 1RM: {new_1rm:.0f}lbs. First PR recorded for this lift."
            )
        max_t = config.MAX_TOKENS_PR
    else:
        persona = persona_module.PERSONA_GYM_ACTIVE
        action = (
            f"User logged set {set_number} on {exercise}: {weight}lbs x {reps} reps. "
            f"Estimated 1RM: {new_1rm:.0f}lbs."
        )
        max_t = config.MAX_TOKENS_GYM_ACK

    system = f"{persona}\n\nUSER CONTEXT:\n{context}"
    try:
        return await call_claude(system=system, user_content=action, max_tokens=max_t)
    except Exception:
        return f"{exercise} {weight}x{reps}. logged."


async def generate_escalation_warning(miss_count: int) -> str:
    context = build_context_string(date.today(), full=False)
    contacts = db.get_contacts_by_tier(min(miss_count, 3))
    contact_name = contacts[0]["name"] if contacts else "your contact"
    persona = persona_module.PERSONA_ESCALATION_USER
    system = f"{persona}\n\nUSER CONTEXT:\n{context}"
    try:
        return await call_claude(
            system=system,
            user_content=f"User has missed {miss_count} consecutive days. {contact_name} gets a text tomorrow if today isn't logged.",
            max_tokens=config.MAX_TOKENS_ESCALATION,
        )
    except Exception:
        return f"day {miss_count} without logging. you know what happens next."


async def generate_escalation_external(miss_count: int, user_name: str) -> str:
    persona = (
        persona_module.PERSONA_ESCALATION_EXTERNAL
        .replace("{user_name}", user_name)
        .replace("{miss_count}", str(miss_count))
    )
    try:
        return await call_claude(
            system=persona,
            user_content=f"Draft the text. User: {user_name}. Days missed: {miss_count}.",
            max_tokens=100,
        )
    except Exception:
        return (
            f"hey, this is {user_name}'s accountability bot. "
            f"just a heads up — they've missed {miss_count} days in a row. "
            f"no action needed, just letting you know."
        )
