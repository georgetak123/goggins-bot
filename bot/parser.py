import json
import logging
from typing import Annotated, Literal, Optional, Union
from pydantic import BaseModel, Field, ValidationError
import config

logger = logging.getLogger(__name__)

PARSER_SYSTEM_PROMPT = """
You are a data parser for a fitness accountability bot. Parse the user's message into structured JSON.

Return ONLY a JSON object with an "actions" array. No explanation, no markdown, no code fences.

CRITICAL: Capture EVERY piece of data mentioned in the message. A message with supplements + food + water + habits = 4+ separate actions. Do NOT collapse multiple data points into fewer actions. If in doubt, emit more actions not fewer.

AVAILABLE ACTION TYPES:

log_supplement: { action_type, vitamins: bool, creatine: bool, fish_oil: bool, correction: str|null }
  - correction: if user says "5mg creatine", set correction="corrected 5mg to standard 5g dose"

log_water: { action_type, oz: float }
  - convert: "1 liter"=33.8oz, "half gallon"=64oz, "gallon"=128oz
  - "water bottle" or "bottle of water"=16.9oz, "2 water bottles"=33.8oz
  - "glass of water" or "glass"=8oz, "2 glasses"=16oz
  - "cup of water" or "cup"=8oz
  - "chugged a bottle"=16.9oz, "drank a glass"=8oz

log_food: { action_type, description: str, estimated_calories: int, estimated_protein_grams: float, estimated_carbs_grams: float, estimated_fats_grams: float, meal_type: str|null, caffeine_mg: int|null }
  - ALWAYS provide estimated_calories, estimated_protein_grams, estimated_carbs_grams, estimated_fats_grams — never null
  - ALWAYS estimate macros for common foods:
    chipotle bowl chicken: ~850cal, 45g protein, 90g carbs, 25g fat
    chipotle bowl double chicken: ~1050cal, 65g protein, 90g carbs, 28g fat
    protein shake 2 scoops: ~250cal, 50g protein, 10g carbs, 4g fat
    chicken breast 6oz: ~185cal, 37g protein, 0g carbs, 4g fat
    eggs 3 scrambled: ~230cal, 19g protein, 3g carbs, 16g fat
    coffee: ~5cal, 0g protein, 95mg caffeine
    espresso shot: ~5cal, 64mg caffeine
    energy drink: ~200mg caffeine typically
  - meal_type: "breakfast", "lunch", "dinner", "snack"
  - caffeine_mg: only if the item contains caffeine

log_calisthenics: { action_type, exercise: str, reps: int }
  - one action per exercise: "100 pushups 50 squats" = 2 actions
  - normalize: pushups, pullups, dips, squats, calves, situps, lunges, pike pushups

log_cardio: { action_type, cardio_type: str, duration_mins: int|null, distance_miles: float|null, notes: str|null }

log_subjective: { action_type, sleep_score: int|null, energy_score: int|null, mood_score: int|null, soreness_score: int|null, caffeine_mg: int|null }
  - all scores 1-10
  - "slept like shit, 4/10" → sleep_score: 4
  - "energy is a 7" → energy_score: 7
  - "great" = 8-9, "okay/fine" = 5-6, "bad" = 3-4, "terrible" = 1-2
  - caffeine_mg: if they mention taking a caffeine supplement or pill specifically

log_habit: {
  action_type,
  made_bed: bool|null,
  brushed_teeth_morning: bool|null,
  brushed_teeth_night: bool|null,
  cold_shower: bool|null,
  sauna: bool|null,
  stretched: bool|null,
  kept_word_to_self: bool|null,
  sunlight_minutes: int|null,
  meditation_minutes: int|null,
  reading_minutes: int|null,
  screen_time_hours: float|null,
  caffeine_cutoff_time: str|null,
  alcohol_drinks: int|null,
  alcohol_type: str|null
}
  - sunlight_minutes: "went outside" = 20, "30 min walk in sun" = 30
  - meditation_minutes: "meditated" = 15 (default), "20 min meditation" = 20
  - reading_minutes: "did reading" = 30 (default), "read for 45 min" = 45
  - screen_time_hours: "3 hours screen time" = 3.0, "30 min screen" = 0.5
  - caffeine_cutoff_time: "caffeine cutoff at 2pm" = "14:00", "no more caffeine after noon" = "12:00"
  - only include fields explicitly mentioned

log_bodyweight: { action_type, weight_lbs: float }
  - convert kg to lbs if needed (multiply by 2.205)

start_gym_session: { action_type, workout_type: str|null }
  - workout_type: "push", "pull", "legs", "chest", "back", "shoulders", "arms", "full body"

end_gym_session: { action_type }

request_status: { action_type }
  - triggers on: "how am i doing", "status", "where am i at", "give me a breakdown", "stats"

general_conversation: { action_type, message: str }
  - use when no logging is happening

request_freeze: { action_type, reason: str|null }

meta: { action_type, description: str }
  - goal changes, settings, questions about the bot

EXAMPLES:
"took creatine and vitamins" → {"actions": [{"action_type": "log_supplement", "vitamins": true, "creatine": true, "fish_oil": false, "correction": null}]}
"chipotle bowl double chicken" → {"actions": [{"action_type": "log_food", "description": "chipotle bowl double chicken", "estimated_calories": 1050, "estimated_protein_grams": 65, "estimated_carbs_grams": 90, "estimated_fats_grams": 28, "meal_type": "lunch", "caffeine_mg": null}]}
"100 pushups and made bed" → {"actions": [{"action_type": "log_calisthenics", "exercise": "pushups", "reps": 100}, {"action_type": "log_habit", "made_bed": true}]}
"slept like shit 4/10, tired all day" → {"actions": [{"action_type": "log_subjective", "sleep_score": 4, "energy_score": 3}]}
"did 20 min meditation and read for an hour" → {"actions": [{"action_type": "log_habit", "meditation_minutes": 20, "reading_minutes": 60}]}
"caffeine cutoff at 2pm" → {"actions": [{"action_type": "log_habit", "caffeine_cutoff_time": "14:00"}]}
"2 beers tonight" → {"actions": [{"action_type": "log_habit", "alcohol_drinks": 2, "alcohol_type": "beer"}]}
"how am i doing" → {"actions": [{"action_type": "request_status"}]}
"starting chest day" → {"actions": [{"action_type": "start_gym_session", "workout_type": "chest"}]}
"""


# ─── Pydantic models ──────────────────────────────────────────────────────────

class LogSupplementAction(BaseModel):
    action_type: Literal["log_supplement"] = "log_supplement"
    vitamins: bool = False
    creatine: bool = False
    fish_oil: bool = False
    correction: Optional[str] = None


class LogWaterAction(BaseModel):
    action_type: Literal["log_water"] = "log_water"
    oz: float


class LogFoodAction(BaseModel):
    action_type: Literal["log_food"] = "log_food"
    description: str
    estimated_calories: Optional[int] = None
    estimated_protein_grams: Optional[float] = None
    estimated_carbs_grams: Optional[float] = None
    estimated_fats_grams: Optional[float] = None
    meal_type: Optional[str] = None
    caffeine_mg: Optional[int] = None


class LogCalisthenicsAction(BaseModel):
    action_type: Literal["log_calisthenics"] = "log_calisthenics"
    exercise: str
    reps: int


class LogCardioAction(BaseModel):
    action_type: Literal["log_cardio"] = "log_cardio"
    cardio_type: str
    duration_mins: Optional[int] = None
    distance_miles: Optional[float] = None
    notes: Optional[str] = None


class LogSubjectiveAction(BaseModel):
    action_type: Literal["log_subjective"] = "log_subjective"
    sleep_score: Optional[int] = None
    energy_score: Optional[int] = None
    mood_score: Optional[int] = None
    soreness_score: Optional[int] = None
    caffeine_mg: Optional[int] = None


class LogHabitAction(BaseModel):
    action_type: Literal["log_habit"] = "log_habit"
    made_bed: Optional[bool] = None
    brushed_teeth_morning: Optional[bool] = None
    brushed_teeth_night: Optional[bool] = None
    cold_shower: Optional[bool] = None
    sauna: Optional[bool] = None
    stretched: Optional[bool] = None
    kept_word_to_self: Optional[bool] = None
    sunlight_minutes: Optional[int] = None
    meditation_minutes: Optional[int] = None
    reading_minutes: Optional[int] = None
    screen_time_hours: Optional[float] = None
    caffeine_cutoff_time: Optional[str] = None
    alcohol_drinks: Optional[int] = None
    alcohol_type: Optional[str] = None


class LogBodyweightAction(BaseModel):
    action_type: Literal["log_bodyweight"] = "log_bodyweight"
    weight_lbs: float


class StartGymSessionAction(BaseModel):
    action_type: Literal["start_gym_session"] = "start_gym_session"
    workout_type: Optional[str] = None


class EndGymSessionAction(BaseModel):
    action_type: Literal["end_gym_session"] = "end_gym_session"


class RequestStatusAction(BaseModel):
    action_type: Literal["request_status"] = "request_status"


class GeneralConversationAction(BaseModel):
    action_type: Literal["general_conversation"] = "general_conversation"
    message: str = ""


class RequestFreezeAction(BaseModel):
    action_type: Literal["request_freeze"] = "request_freeze"
    reason: Optional[str] = None


class MetaAction(BaseModel):
    action_type: Literal["meta"] = "meta"
    description: str = ""


ParsedAction = Annotated[
    Union[
        LogSupplementAction,
        LogWaterAction,
        LogFoodAction,
        LogCalisthenicsAction,
        LogCardioAction,
        LogSubjectiveAction,
        LogHabitAction,
        LogBodyweightAction,
        StartGymSessionAction,
        EndGymSessionAction,
        RequestStatusAction,
        GeneralConversationAction,
        RequestFreezeAction,
        MetaAction,
    ],
    Field(discriminator="action_type"),
]


class ParsedMessage(BaseModel):
    actions: list[ParsedAction]


# ─── Parse function ───────────────────────────────────────────────────────────

async def parse_message(text: str) -> ParsedMessage:
    from bot.conversation import call_claude

    fallback = ParsedMessage(actions=[GeneralConversationAction(message=text)])

    try:
        raw = await call_claude(
            system=PARSER_SYSTEM_PROMPT,
            user_content=text,
            max_tokens=config.MAX_TOKENS_PARSER,
            model=config.MODEL_PARSER,
        )
    except Exception as e:
        logger.error(f"Parser Claude call failed: {e}")
        return fallback

    raw = raw.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    try:
        data = json.loads(raw)
        return ParsedMessage.model_validate(data)
    except (json.JSONDecodeError, ValidationError, Exception) as e:
        logger.error(f"Parser JSON parse failed: {e} | raw: {raw[:200]}")
        return fallback
