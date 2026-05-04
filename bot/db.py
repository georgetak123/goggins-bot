import logging
from datetime import date, datetime, timezone
from typing import Optional
from supabase import create_client, Client
import config

logger = logging.getLogger(__name__)

_client: Optional[Client] = None


def get_client() -> Client:
    global _client
    if _client is None:
        _client = create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_KEY)
    return _client


# ─── daily_log ────────────────────────────────────────────────────────────────
# Columns: id, date, vitamins, creatine, fish_oil, water_oz,
#          protein_grams, carbs_grams, fats_grams, total_calories,
#          caffeine_mg, caffeine_cutoff_time,
#          first_meal_time, last_meal_time,
#          mood_score, energy_score, soreness_score, sleep_score,
#          bodyweight_lbs,
#          brushed_teeth_morning, brushed_teeth_night, made_bed,
#          stretched, cold_shower, sauna, kept_word_to_self,
#          sunlight_minutes, meditation_minutes, reading_minutes,
#          screen_time_hours, alcohol_drinks, alcohol_type, notes,
#          created_at

def get_daily_log(date_val: date) -> Optional[dict]:
    try:
        result = (
            get_client()
            .table("daily_log")
            .select("*")
            .eq("date", str(date_val))
            .execute()
        )
        return result.data[0] if result.data else None
    except Exception as e:
        logger.error(f"get_daily_log failed: {e}")
        return None


def upsert_daily_log(date_val: date, **fields) -> dict:
    try:
        data = {"date": str(date_val), **fields}
        result = (
            get_client()
            .table("daily_log")
            .upsert(data, on_conflict="date")
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"upsert_daily_log failed: {e}")
        return {}


def get_daily_logs(start: date, end: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("daily_log")
            .select("*")
            .gte("date", str(start))
            .lte("date", str(end))
            .order("date", desc=True)
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_daily_logs failed: {e}")
        return []


# ─── calisthenics ─────────────────────────────────────────────────────────────

def log_calisthenics(date_val: date, exercise: str, reps: int) -> dict:
    try:
        result = (
            get_client()
            .table("calisthenics")
            .insert({
                "date": str(date_val),
                "exercise": exercise.lower().strip(),
                "reps": reps,
            })
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"log_calisthenics failed: {e}")
        return {}


def get_calisthenics_today(date_val: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("calisthenics")
            .select("*")
            .eq("date", str(date_val))
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_calisthenics_today failed: {e}")
        return []


def get_calisthenics_in_range(start: date, end: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("calisthenics")
            .select("*")
            .gte("date", str(start))
            .lte("date", str(end))
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_calisthenics_in_range failed: {e}")
        return []


# ─── food_log ─────────────────────────────────────────────────────────────────

def log_food(
    date_val: date,
    description: str,
    estimated_calories: Optional[int] = None,
    estimated_protein_grams: Optional[float] = None,
    estimated_carbs_grams: Optional[float] = None,
    estimated_fats_grams: Optional[float] = None,
    meal_type: Optional[str] = None,
    photo_url: Optional[str] = None,
) -> dict:
    try:
        now_str = datetime.now(timezone.utc).isoformat()
        data = {
            "date": str(date_val),
            "description": description,
            "estimated_calories": estimated_calories,
            "estimated_protein_grams": estimated_protein_grams,
            "estimated_carbs_grams": estimated_carbs_grams,
            "estimated_fats_grams": estimated_fats_grams,
            "meal_type": meal_type,
            "photo_url": photo_url,
        }
        logger.info(f"log_food insert: {description} | cal={estimated_calories} prot={estimated_protein_grams}")
        result = get_client().table("food_log").insert(data).execute()
        logger.info(f"log_food result: {result.data}")
        if result.data:
            _sync_food_totals_to_daily_log(date_val, now_str)
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"log_food failed: {e}")
        return {}


def _sync_food_totals_to_daily_log(date_val: date, logged_at: str) -> None:
    entries = get_food_log_today(date_val)
    total_cal = sum(e.get("estimated_calories") or 0 for e in entries)
    total_protein = sum(e.get("estimated_protein_grams") or 0 for e in entries)
    total_carbs = sum(e.get("estimated_carbs_grams") or 0 for e in entries)
    total_fats = sum(e.get("estimated_fats_grams") or 0 for e in entries)

    existing = get_daily_log(date_val) or {}
    updates: dict = {
        "total_calories": total_cal,
        "protein_grams": total_protein,
        "carbs_grams": total_carbs,
        "fats_grams": total_fats,
        "last_meal_time": logged_at,
    }
    if not existing.get("first_meal_time"):
        updates["first_meal_time"] = logged_at

    upsert_daily_log(date_val, **updates)


def get_food_log_today(date_val: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("food_log")
            .select("*")
            .eq("date", str(date_val))
            .order("logged_at")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_food_log_today failed: {e}")
        return []


# ─── cardio ───────────────────────────────────────────────────────────────────

def log_cardio(
    date_val: date,
    cardio_type: str,
    duration_mins: Optional[int] = None,
    distance_miles: Optional[float] = None,
    notes: Optional[str] = None,
) -> dict:
    try:
        result = (
            get_client()
            .table("cardio")
            .insert({
                "date": str(date_val),
                "cardio_type": cardio_type,
                "duration_mins": duration_mins,
                "distance_miles": distance_miles,
                "notes": notes,
            })
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"log_cardio failed: {e}")
        return {}


def get_cardio_in_range(start: date, end: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("cardio")
            .select("*")
            .gte("date", str(start))
            .lte("date", str(end))
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_cardio_in_range failed: {e}")
        return []


# ─── gym_sessions ─────────────────────────────────────────────────────────────

def start_gym_session(workout_type: Optional[str] = None) -> str:
    try:
        result = (
            get_client()
            .table("gym_sessions")
            .insert({
                "started_at": datetime.now(timezone.utc).isoformat(),
                "workout_type": workout_type,
                "status": "active",
            })
            .execute()
        )
        return result.data[0]["id"] if result.data else ""
    except Exception as e:
        logger.error(f"start_gym_session failed: {e}")
        return ""


def end_gym_session(session_id: str, total_volume: float) -> dict:
    try:
        result = (
            get_client()
            .table("gym_sessions")
            .update({
                "ended_at": datetime.now(timezone.utc).isoformat(),
                "status": "complete",
                "total_volume": total_volume,
            })
            .eq("id", session_id)
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"end_gym_session failed: {e}")
        return {}


def get_gym_session(session_id: str) -> Optional[dict]:
    try:
        result = (
            get_client()
            .table("gym_sessions")
            .select("*")
            .eq("id", session_id)
            .execute()
        )
        return result.data[0] if result.data else None
    except Exception as e:
        logger.error(f"get_gym_session failed: {e}")
        return None


def get_gym_sessions_in_range(start: date, end: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("gym_sessions")
            .select("*")
            .gte("started_at", str(start))
            .lte("started_at", str(end) + "T23:59:59")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_gym_sessions_in_range failed: {e}")
        return []


# ─── gym_sets ─────────────────────────────────────────────────────────────────

def log_gym_set(
    session_id: str,
    exercise: str,
    weight_lbs: float,
    reps: int,
    set_number: int,
    estimated_1rm: float,
    is_pr: bool = False,
) -> dict:
    try:
        result = (
            get_client()
            .table("gym_sets")
            .insert({
                "session_id": session_id,
                "exercise": exercise.lower().strip(),
                "weight_lbs": weight_lbs,
                "reps": reps,
                "set_number": set_number,
                "estimated_1rm": round(estimated_1rm, 1),
                "is_pr": is_pr,
            })
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"log_gym_set failed: {e}")
        return {}


def get_session_sets(session_id: str) -> list[dict]:
    try:
        result = (
            get_client()
            .table("gym_sets")
            .select("*")
            .eq("session_id", session_id)
            .order("logged_at")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_session_sets failed: {e}")
        return []


def get_sets_for_exercise_in_session(session_id: str, exercise: str) -> list[dict]:
    try:
        result = (
            get_client()
            .table("gym_sets")
            .select("*")
            .eq("session_id", session_id)
            .eq("exercise", exercise.lower().strip())
            .order("logged_at")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_sets_for_exercise_in_session failed: {e}")
        return []


def get_gym_sets_in_range(start: date, end: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("gym_sets")
            .select("*")
            .gte("logged_at", str(start))
            .lte("logged_at", str(end) + "T23:59:59")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_gym_sets_in_range failed: {e}")
        return []


# ─── prs ──────────────────────────────────────────────────────────────────────

def get_current_pr(exercise: str) -> Optional[dict]:
    try:
        result = (
            get_client()
            .table("prs")
            .select("*")
            .eq("exercise", exercise.lower().strip())
            .execute()
        )
        return result.data[0] if result.data else None
    except Exception as e:
        logger.error(f"get_current_pr failed: {e}")
        return None


def upsert_pr(exercise: str, weight_lbs: float, reps: int, estimated_1rm: float) -> dict:
    try:
        existing = get_current_pr(exercise)
        data = {
            "exercise": exercise.lower().strip(),
            "weight_lbs": weight_lbs,
            "reps": reps,
            "estimated_1rm": round(estimated_1rm, 1),
            "achieved_at": datetime.now(timezone.utc).isoformat(),
        }
        if existing:
            result = (
                get_client()
                .table("prs")
                .update(data)
                .eq("exercise", exercise.lower().strip())
                .execute()
            )
        else:
            result = get_client().table("prs").insert(data).execute()
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"upsert_pr failed: {e}")
        return {}


def get_prs_achieved_in_range(start: date, end: date) -> list[dict]:
    try:
        result = (
            get_client()
            .table("prs")
            .select("*")
            .gte("achieved_at", str(start))
            .lte("achieved_at", str(end) + "T23:59:59")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_prs_achieved_in_range failed: {e}")
        return []


# ─── body_photos ──────────────────────────────────────────────────────────────

def log_body_photo(date_val: date, photo_url: str, angle: Optional[str] = None) -> dict:
    try:
        result = (
            get_client()
            .table("body_photos")
            .insert({
                "date": str(date_val),
                "photo_url": photo_url,
                "angle": angle,
            })
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"log_body_photo failed: {e}")
        return {}


# ─── bot_state ────────────────────────────────────────────────────────────────

def get_bot_state() -> dict:
    try:
        result = (
            get_client()
            .table("bot_state")
            .select("*")
            .eq("id", 1)
            .execute()
        )
        if result.data:
            return result.data[0]
        init = {"id": 1, "current_mode": "idle", "active_session_id": None}
        get_client().table("bot_state").insert(init).execute()
        return init
    except Exception as e:
        logger.error(f"get_bot_state failed: {e}")
        return {"id": 1, "current_mode": "idle", "active_session_id": None}


def update_bot_state(**fields) -> dict:
    try:
        data = {"id": 1, "updated_at": datetime.now(timezone.utc).isoformat(), **fields}
        result = get_client().table("bot_state").upsert(data).execute()
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"update_bot_state failed: {e}")
        return {}


# ─── messages_sent ────────────────────────────────────────────────────────────

def log_message_sent(
    recipient: str, body: str, category: str, tier: Optional[int] = None
) -> dict:
    try:
        result = (
            get_client()
            .table("messages_sent")
            .insert({
                "recipient": recipient,
                "body": body,
                "category": category,
                "tier": tier,
                "sent_at": datetime.now(timezone.utc).isoformat(),
            })
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"log_message_sent failed: {e}")
        return {}


def get_recent_messages_sent(limit: int = 5) -> list[dict]:
    try:
        result = (
            get_client()
            .table("messages_sent")
            .select("*")
            .order("sent_at", desc=True)
            .limit(limit)
            .execute()
        )
        return list(reversed(result.data or []))
    except Exception as e:
        logger.error(f"get_recent_messages_sent failed: {e}")
        return []


def get_escalation_count_this_week() -> int:
    try:
        from datetime import timedelta
        week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        result = (
            get_client()
            .table("messages_sent")
            .select("id")
            .eq("category", "escalation_external")
            .gte("sent_at", week_ago)
            .execute()
        )
        return len(result.data or [])
    except Exception as e:
        logger.error(f"get_escalation_count_this_week failed: {e}")
        return 0


# ─── contacts ─────────────────────────────────────────────────────────────────

def get_contacts_by_tier(tier: int) -> list[dict]:
    try:
        result = (
            get_client()
            .table("contacts")
            .select("*")
            .eq("tier", tier)
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_contacts_by_tier failed: {e}")
        return []


def add_contact(name: str, telegram_chat_id: str, tier: int) -> dict:
    try:
        result = (
            get_client()
            .table("contacts")
            .insert({
                "name": name,
                "telegram_chat_id": telegram_chat_id,
                "tier": tier,
            })
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"add_contact failed: {e}")
        return {}


# ─── freezes ──────────────────────────────────────────────────────────────────

def get_freezes_this_month(year: int, month: int) -> int:
    try:
        import calendar
        last_day = calendar.monthrange(year, month)[1]
        start = f"{year}-{month:02d}-01"
        end = f"{year}-{month:02d}-{last_day:02d}"
        result = (
            get_client()
            .table("freezes")
            .select("id")
            .gte("date_used", start)
            .lte("date_used", end)
            .execute()
        )
        return len(result.data or [])
    except Exception as e:
        logger.error(f"get_freezes_this_month failed: {e}")
        return 0


def add_freeze(date_val: date, reason: Optional[str] = None) -> dict:
    try:
        result = (
            get_client()
            .table("freezes")
            .insert({"date_used": str(date_val), "reason": reason})
            .execute()
        )
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"add_freeze failed: {e}")
        return {}


# ─── goals ────────────────────────────────────────────────────────────────────

def get_goals() -> list[dict]:
    try:
        result = (
            get_client()
            .table("goals")
            .select("*")
            .order("metric")
            .execute()
        )
        return result.data or []
    except Exception as e:
        logger.error(f"get_goals failed: {e}")
        return []


def upsert_goal(metric: str, target_value: float, unit: str) -> dict:
    try:
        existing = (
            get_client()
            .table("goals")
            .select("*")
            .eq("metric", metric)
            .execute()
        )
        data = {"metric": metric, "target_value": target_value, "unit": unit}
        if existing.data:
            result = (
                get_client()
                .table("goals")
                .update(data)
                .eq("metric", metric)
                .execute()
            )
        else:
            result = get_client().table("goals").insert(data).execute()
        return result.data[0] if result.data else {}
    except Exception as e:
        logger.error(f"upsert_goal failed: {e}")
        return {}


# ─── storage ──────────────────────────────────────────────────────────────────

def upload_photo(path: str, data: bytes, content_type: str = "image/jpeg") -> Optional[str]:
    try:
        get_client().storage.from_(config.PHOTO_BUCKET).upload(
            path=path,
            file=data,
            file_options={"content-type": content_type, "upsert": "false"},
        )
        url_response = get_client().storage.from_(config.PHOTO_BUCKET).create_signed_url(
            path, expires_in=86400 * 365
        )
        return url_response.get("signedURL") or url_response.get("signed_url")
    except Exception as e:
        logger.error(f"upload_photo failed: {e}")
        return None
