import json
import logging
from typing import Optional
import config
from bot import db, conversation

logger = logging.getLogger(__name__)

GYM_EXIT_TRIGGERS = {"done", "finished", "out", "session done", "done with gym", "leaving", "that's it"}

GYM_SET_PARSER_PROMPT = """
Parse a gym set entry. The user is in an active gym session.

Common patterns:
- "bench 185x5" → exercise=bench press, weight=185, reps=5
- "squat 225 5" → exercise=squat, weight=225, reps=5
- "ohp 95x8x8x6" → three sets: 95x8, 95x8, 95x6
- "incline db 60s 10" → exercise=incline dumbbell press, weight=60, reps=10
- "deadlift 315 3" → exercise=deadlift, weight=315, reps=3
- "curls 35 12" → exercise=bicep curl, weight=35, reps=12

Return ONLY valid JSON. No markdown, no explanation.

If this looks like one or more gym sets:
{"sets": [{"exercise": "normalized name", "weight_lbs": float, "reps": int}, ...]}

If this is NOT a set (e.g., "water break", "how long have i been here", "feeling good"):
{"sets": null, "non_set": true}

Normalize exercise names: "bench press", "squat", "deadlift", "overhead press",
"incline press", "incline dumbbell press", "dumbbell press", "pullups", "dips",
"bicep curl", "tricep pushdown", "leg press", "Romanian deadlift", etc.
"""


def calculate_1rm(weight_lbs: float, reps: int) -> float:
    if reps <= 1:
        return weight_lbs
    return weight_lbs * (1 + reps / 30)


async def parse_gym_set_message(text: str) -> dict:
    fallback = {"sets": None, "non_set": True}
    try:
        from bot.conversation import call_claude
        raw = await call_claude(
            system=GYM_SET_PARSER_PROMPT,
            user_content=text,
            max_tokens=300,
            model=config.MODEL_PARSER,
        )
        raw = raw.strip()
        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        return json.loads(raw)
    except Exception as e:
        logger.error(f"gym set parse failed: {e}")
        return fallback


async def handle_start_session(workout_type: Optional[str]) -> str:
    session_id = db.start_gym_session(workout_type)
    if not session_id:
        return "couldn't start session. try again."
    db.update_bot_state(current_mode="gym_active", active_session_id=session_id)
    type_str = f" {workout_type}" if workout_type else ""
    return f"session live.{type_str} send sets as you go. \"done\" when you're out."


async def handle_end_session(session_id: str) -> str:
    sets = db.get_session_sets(session_id)
    session = db.get_gym_session(session_id)

    if not sets:
        db.end_gym_session(session_id, 0)
        db.update_bot_state(current_mode="idle", active_session_id=None)
        return "session ended. nothing logged."

    total_volume = sum(
        (s.get("weight_lbs") or 0) * (s.get("reps") or 0) for s in sets
    )
    db.end_gym_session(session_id, total_volume)
    db.update_bot_state(current_mode="idle", active_session_id=None)

    exercises: dict[str, list[str]] = {}
    for s in sets:
        ex = s.get("exercise", "?")
        if ex not in exercises:
            exercises[ex] = []
        exercises[ex].append(f"{s.get('weight_lbs')}x{s.get('reps')}")

    prs_hit = [s for s in sets if s.get("is_pr")]

    elapsed_str = ""
    if session and session.get("started_at"):
        from datetime import datetime, timezone
        try:
            start_dt = datetime.fromisoformat(session["started_at"].replace("Z", "+00:00"))
            elapsed = int((datetime.now(timezone.utc) - start_dt).total_seconds() / 60)
            elapsed_str = f" | {elapsed} min"
        except Exception:
            pass

    lines = [f"session done{elapsed_str}. {total_volume:,.0f}lbs total volume."]
    for ex, set_list in exercises.items():
        lines.append(f"  {ex}: {', '.join(set_list)}")
    if prs_hit:
        pr_strs = [f"{p['exercise']} {p['weight_lbs']}x{p['reps']}" for p in prs_hit]
        lines.append(f"PRs: {', '.join(pr_strs)}")

    summary = "\n".join(lines)

    try:
        reply = await conversation.generate_reply(
            action_summary=f"User just finished a gym session.\n\n{summary}",
            persona_type="PERSONA_LOG_ACK",
            max_tokens=config.MAX_TOKENS_SCHEDULED,
        )
        return f"{summary}\n\n{reply}"
    except Exception:
        return summary


async def handle_gym_message(text: str, session_id: str) -> str:
    text_lower = text.lower().strip()

    if text_lower in GYM_EXIT_TRIGGERS or any(t in text_lower for t in GYM_EXIT_TRIGGERS):
        return await handle_end_session(session_id)

    parsed = await parse_gym_set_message(text)

    if not parsed.get("sets"):
        from bot import parser as p, handlers as h
        try:
            parsed_msg = await p.parse_message(text)
            return await h.process_and_reply(parsed_msg, text)
        except Exception:
            return "still in gym mode. send sets or say done."

    responses = []
    for set_data in parsed["sets"]:
        exercise = set_data.get("exercise", "unknown")
        weight = float(set_data.get("weight_lbs", 0))
        reps = int(set_data.get("reps", 0))

        if weight <= 0 or reps <= 0:
            continue

        existing_sets = db.get_sets_for_exercise_in_session(session_id, exercise)
        set_number = len(existing_sets) + 1
        new_1rm = calculate_1rm(weight, reps)

        current_pr = db.get_current_pr(exercise)
        old_pr_1rm = current_pr.get("estimated_1rm") if current_pr else None
        is_pr = old_pr_1rm is None or new_1rm > old_pr_1rm

        db.log_gym_set(
            session_id=session_id,
            exercise=exercise,
            weight_lbs=weight,
            reps=reps,
            set_number=set_number,
            estimated_1rm=new_1rm,
            is_pr=is_pr,
        )

        if is_pr:
            db.upsert_pr(exercise, weight, reps, new_1rm)

        reply = await conversation.generate_gym_reply(
            exercise=exercise,
            weight=weight,
            reps=reps,
            set_number=set_number,
            is_pr=is_pr,
            old_pr_1rm=old_pr_1rm,
            new_1rm=new_1rm,
        )
        responses.append(reply)

    return "\n".join(responses) if responses else "logged."
