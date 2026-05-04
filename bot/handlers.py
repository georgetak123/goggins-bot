import logging
from datetime import date
from telegram import Update
from telegram.ext import ContextTypes
from bot import db, conversation, analytics, gym_mode, vision, crm
from bot.parser import (
    ParsedMessage,
    LogSupplementAction, LogWaterAction, LogFoodAction,
    LogCalisthenicsAction, LogCardioAction, LogSubjectiveAction,
    LogHabitAction, LogBodyweightAction, StartGymSessionAction,
    EndGymSessionAction, RequestFreezeAction,
)
import config

logger = logging.getLogger(__name__)


def _is_authorized(update: Update) -> bool:
    return bool(update.effective_user and update.effective_user.id == config.TELEGRAM_CHAT_ID)


async def _reply(update: Update, text: str) -> None:
    await update.message.reply_text(text)


# ─── Action processors ────────────────────────────────────────────────────────

def _process_supplement(action: LogSupplementAction) -> str:
    updates: dict = {}
    logged = []
    if action.vitamins:
        updates["vitamins"] = True
        logged.append("vitamins")
    if action.creatine:
        updates["creatine"] = True
        logged.append("creatine")
    if action.fish_oil:
        updates["fish_oil"] = True
        logged.append("fish oil")
    if updates:
        db.upsert_daily_log(date.today(), **updates)
    note = f" [note: {action.correction}]" if action.correction else ""
    return f"logged supplements: {', '.join(logged) or 'none'}{note}"


def _process_water(action: LogWaterAction) -> str:
    existing = db.get_daily_log(date.today()) or {}
    current = float(existing.get("water_oz") or 0)
    new_total = current + action.oz
    db.upsert_daily_log(date.today(), water_oz=new_total)
    return f"logged {action.oz:.0f}oz water (today total: {new_total:.0f}oz)"


def _process_food(action: LogFoodAction) -> str:
    db.log_food(
        date_val=date.today(),
        description=action.description,
        estimated_calories=action.estimated_calories,
        estimated_protein_grams=action.estimated_protein_grams,
        estimated_carbs_grams=action.estimated_carbs_grams,
        estimated_fats_grams=action.estimated_fats_grams,
        meal_type=action.meal_type,
    )
    if action.caffeine_mg:
        existing = db.get_daily_log(date.today()) or {}
        current_caffeine = int(existing.get("caffeine_mg") or 0)
        db.upsert_daily_log(date.today(), caffeine_mg=current_caffeine + action.caffeine_mg)
    macro_str = ""
    if action.estimated_calories:
        macro_str = f" (~{action.estimated_calories}cal"
        if action.estimated_protein_grams:
            macro_str += f", {action.estimated_protein_grams:.0f}g protein"
        macro_str += ")"
    return f"logged food: {action.description}{macro_str}"


def _process_calisthenics(action: LogCalisthenicsAction) -> str:
    db.log_calisthenics(date.today(), action.exercise, action.reps)
    entries = db.get_calisthenics_today(date.today())
    total = sum(e.get("reps", 0) for e in entries if e.get("exercise") == action.exercise.lower())
    return f"logged {action.reps} {action.exercise} (today total: {total})"


def _process_cardio(action: LogCardioAction) -> str:
    db.log_cardio(
        date_val=date.today(),
        cardio_type=action.cardio_type,
        duration_mins=action.duration_mins,
        distance_miles=action.distance_miles,
        notes=action.notes,
    )
    parts = [action.cardio_type]
    if action.duration_mins:
        parts.append(f"{action.duration_mins} min")
    if action.distance_miles:
        parts.append(f"{action.distance_miles} miles")
    return f"logged cardio: {' | '.join(parts)}"


def _process_subjective(action: LogSubjectiveAction) -> str:
    updates: dict = {}
    logged = []
    if action.sleep_score is not None:
        updates["sleep_score"] = action.sleep_score
        logged.append(f"sleep {action.sleep_score}/10")
    if action.energy_score is not None:
        updates["energy_score"] = action.energy_score
        logged.append(f"energy {action.energy_score}/10")
    if action.mood_score is not None:
        updates["mood_score"] = action.mood_score
        logged.append(f"mood {action.mood_score}/10")
    if action.soreness_score is not None:
        updates["soreness_score"] = action.soreness_score
        logged.append(f"soreness {action.soreness_score}/10")
    if action.caffeine_mg is not None:
        existing = db.get_daily_log(date.today()) or {}
        current = int(existing.get("caffeine_mg") or 0)
        updates["caffeine_mg"] = current + action.caffeine_mg
        logged.append(f"caffeine +{action.caffeine_mg}mg")
    if updates:
        db.upsert_daily_log(date.today(), **updates)
    return f"logged: {', '.join(logged)}" if logged else "nothing to log"


def _process_habits(action: LogHabitAction) -> str:
    updates: dict = {}
    logged = []

    bool_habits = [
        "made_bed", "brushed_teeth_morning", "brushed_teeth_night",
        "cold_shower", "sauna", "stretched", "kept_word_to_self",
    ]
    for habit in bool_habits:
        val = getattr(action, habit, None)
        if val is not None:
            updates[habit] = val
            if val:
                logged.append(habit.replace("_", " "))

    if action.sunlight_minutes is not None:
        updates["sunlight_minutes"] = action.sunlight_minutes
        logged.append(f"sunlight {action.sunlight_minutes}min")

    if action.meditation_minutes is not None:
        updates["meditation_minutes"] = action.meditation_minutes
        logged.append(f"meditation {action.meditation_minutes}min")

    if action.reading_minutes is not None:
        updates["reading_minutes"] = action.reading_minutes
        logged.append(f"reading {action.reading_minutes}min")

    if action.screen_time_hours is not None:
        updates["screen_time_hours"] = action.screen_time_hours
        logged.append(f"screen time {action.screen_time_hours}h")

    if action.caffeine_cutoff_time is not None:
        updates["caffeine_cutoff_time"] = action.caffeine_cutoff_time
        logged.append(f"caffeine cutoff {action.caffeine_cutoff_time}")

    if action.alcohol_drinks is not None:
        existing = db.get_daily_log(date.today()) or {}
        current_drinks = int(existing.get("alcohol_drinks") or 0)
        updates["alcohol_drinks"] = current_drinks + action.alcohol_drinks
        if action.alcohol_type:
            updates["alcohol_type"] = action.alcohol_type
        logged.append(f"{action.alcohol_drinks} {action.alcohol_type or 'drinks'} alcohol")

    if updates:
        db.upsert_daily_log(date.today(), **updates)
    return f"logged habits: {', '.join(logged)}" if logged else "habits logged"


def _process_bodyweight(action) -> str:
    db.upsert_daily_log(date.today(), bodyweight_lbs=action.weight_lbs)
    return f"logged bodyweight: {action.weight_lbs} lbs"


async def _process_freeze(action: RequestFreezeAction) -> str:
    today = date.today()
    used = db.get_freezes_this_month(today.year, today.month)
    if used >= config.FREEZE_LIMIT_PER_MONTH:
        return f"freeze rejected: already used {used} freeze this month. max is {config.FREEZE_LIMIT_PER_MONTH}."
    db.add_freeze(today, action.reason)
    return f"freeze applied for {today}. escalation paused tomorrow."


# ─── Core dispatch ────────────────────────────────────────────────────────────

async def process_and_reply(parsed: ParsedMessage, original_text: str) -> str:
    actions = parsed.actions

    for action in actions:
        if action.action_type == "request_status":
            return await conversation.generate_status_check()
        if action.action_type == "start_gym_session":
            return await gym_mode.handle_start_session(action.workout_type)

    is_pure_conversation = all(
        a.action_type in ("general_conversation", "meta") for a in actions
    )
    if is_pure_conversation:
        return await conversation.generate_reply(
            action_summary=f'User is talking without logging: "{original_text}"',
            persona_type="PERSONA_LOG_ACK",
            user_message=original_text,
            max_tokens=config.MAX_TOKENS_LOG_ACK,
        )

    summaries = []
    for action in actions:
        try:
            if action.action_type == "log_supplement":
                summaries.append(_process_supplement(action))
            elif action.action_type == "log_water":
                summaries.append(_process_water(action))
            elif action.action_type == "log_food":
                summaries.append(_process_food(action))
            elif action.action_type == "log_calisthenics":
                summaries.append(_process_calisthenics(action))
            elif action.action_type == "log_cardio":
                summaries.append(_process_cardio(action))
            elif action.action_type == "log_subjective":
                summaries.append(_process_subjective(action))
            elif action.action_type == "log_habit":
                summaries.append(_process_habits(action))
            elif action.action_type == "log_bodyweight":
                summaries.append(_process_bodyweight(action))
            elif action.action_type == "end_gym_session":
                state = db.get_bot_state()
                sid = state.get("active_session_id")
                if sid:
                    return await gym_mode.handle_end_session(sid)
                summaries.append("no active gym session to end")
            elif action.action_type == "request_freeze":
                summaries.append(await _process_freeze(action))
            elif action.action_type in ("general_conversation", "meta"):
                pass
        except Exception as e:
            logger.error(f"process_action failed for {action.action_type}: {e}")
            summaries.append(f"{action.action_type}: FAILED ({e})")

    action_description = "; ".join(summaries) if summaries else "unknown action"

    return await conversation.generate_reply(
        action_summary=action_description,
        persona_type="PERSONA_LOG_ACK",
        user_message=original_text,
        max_tokens=config.MAX_TOKENS_LOG_ACK,
    )


# ─── Telegram handlers ────────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    text = update.message.text or ""
    bot_state = db.get_bot_state()
    try:
        if bot_state.get("current_mode") == "gym_active":
            session_id = bot_state.get("active_session_id", "")
            response = await gym_mode.handle_gym_message(text, session_id)
        else:
            from bot.parser import parse_message
            parsed = await parse_message(text)
            response = await process_and_reply(parsed, text)
    except Exception as e:
        logger.error(f"handle_message error: {e}")
        response = "something went wrong on my end. try again."
    await _reply(update, response)
    db.log_message_sent(str(config.TELEGRAM_CHAT_ID), response, "reply", None)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    try:
        photo = update.message.photo[-1]
        tg_file = await context.bot.get_file(photo.file_id)
        file_bytes = await tg_file.download_as_bytearray()
        caption = update.message.caption or ""
        response = await vision.handle_photo(bytes(file_bytes), caption=caption)
    except Exception as e:
        logger.error(f"handle_photo error: {e}")
        response = "photo received but something broke. try again."
    await _reply(update, response)
    db.log_message_sent(str(config.TELEGRAM_CHAT_ID), response, "reply", None)


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    streak = analytics.current_streak()
    await _reply(update, f"bot is live. streak is {streak}. text me anything to log it.")


async def handle_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    try:
        response = await conversation.generate_status_check()
    except Exception as e:
        logger.error(f"handle_status error: {e}")
        response = "can't pull status right now."
    await _reply(update, response)
    db.log_message_sent(str(config.TELEGRAM_CHAT_ID), response, "status", None)


async def handle_freeze(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    today = date.today()
    used = db.get_freezes_this_month(today.year, today.month)
    if used >= config.FREEZE_LIMIT_PER_MONTH:
        await _reply(update, "already used your freeze this month.")
        return
    db.add_freeze(today)
    await _reply(update, f"freeze logged for {today}. escalation is off tomorrow.")


async def handle_test_morning(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    try:
        msg = await conversation.generate_scheduled_message("PERSONA_MORNING")
        await _reply(update, msg)
        db.log_message_sent(str(config.TELEGRAM_CHAT_ID), msg, "morning", None)
    except Exception as e:
        logger.error(f"test_morning error: {e}")
        await _reply(update, "test failed. check logs.")


async def handle_test_evening(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    try:
        msg = await conversation.generate_scheduled_message("PERSONA_EVENING")
        await _reply(update, msg)
        db.log_message_sent(str(config.TELEGRAM_CHAT_ID), msg, "evening", None)
    except Exception as e:
        logger.error(f"test_evening error: {e}")
        await _reply(update, "test failed. check logs.")


async def handle_add_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    args = context.args or []
    if len(args) < 3:
        await _reply(
            update,
            "usage: /add_contact <name> <telegram_chat_id> <tier>\n"
            "tier 1 = warning only, tier 2 = 2nd miss, tier 3 = 3rd miss+\n"
            "have them message @userinfobot to get their chat ID",
        )
        return
    name, chat_id_str = args[0], args[1]
    try:
        tier = int(args[2])
        if tier not in (1, 2, 3):
            raise ValueError
    except ValueError:
        await _reply(update, "tier must be 1, 2, or 3.")
        return
    contact = db.add_contact(name, chat_id_str, tier)
    if contact:
        await _reply(update, f"contact added: {name} (tier {tier}).")
    else:
        await _reply(update, "failed to add contact.")


async def handle_goal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    args = context.args or []
    if len(args) < 2:
        goals = db.get_goals()
        if goals:
            lines = [f"{g['metric']}: {g['target_value']} {g['unit']}" for g in goals]
            await _reply(update, "current goals:\n" + "\n".join(lines))
        else:
            await _reply(
                update,
                "no goals set.\nusage: /goal <metric> <value> [unit]\nexample: /goal protein 150 g/day",
            )
        return
    metric = args[0].lower()
    try:
        value = float(args[1])
    except ValueError:
        await _reply(update, f"value must be a number. got: {args[1]}")
        return
    unit = args[2] if len(args) > 2 else ""
    db.upsert_goal(metric, value, unit)
    await _reply(update, f"goal set: {metric} = {value} {unit}".strip())


async def handle_gym_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    bot_state = db.get_bot_state()
    if bot_state.get("current_mode") != "gym_active":
        await _reply(update, "no active gym session.")
        return
    session_id = bot_state.get("active_session_id")
    sets = db.get_session_sets(session_id)
    if not sets:
        await _reply(update, "session active but no sets logged yet.")
        return
    exercises: dict[str, list[str]] = {}
    for s in sets:
        ex = s.get("exercise", "?")
        if ex not in exercises:
            exercises[ex] = []
        exercises[ex].append(f"{s.get('weight_lbs')}x{s.get('reps')}")
    total_vol = sum((s.get("weight_lbs") or 0) * (s.get("reps") or 0) for s in sets)
    lines = [f"active session — {total_vol:,.0f}lbs so far"]
    for ex, set_list in exercises.items():
        lines.append(f"  {ex}: {', '.join(set_list)}")
    await _reply(update, "\n".join(lines))


async def handle_cancel_gym(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    bot_state = db.get_bot_state()
    if bot_state.get("current_mode") != "gym_active":
        await _reply(update, "no active session.")
        return
    session_id = bot_state.get("active_session_id")
    if session_id:
        db.end_gym_session(session_id, 0)
    db.update_bot_state(current_mode="idle", active_session_id=None)
    await _reply(update, "session cancelled.")


async def handle_crm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    args = context.args or []
    text = " ".join(args).strip()
    if not text:
        await _reply(
            update,
            "crm ready. try:\n"
            "/crm add John Smith, recruiter at CBRE, found on LinkedIn\n"
            "/crm pipeline\n"
            "/crm followups\n"
            "/crm send email to john@cbre.com, John Smith at CBRE",
        )
        return
    try:
        response = await crm.handle_crm_message(text)
    except Exception as e:
        logger.error(f"handle_crm error: {e}")
        response = f"crm error: {e}"
    await _reply(update, response)
