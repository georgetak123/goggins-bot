import base64
import logging
import uuid
from datetime import date
from typing import Optional
import config
from bot import db

logger = logging.getLogger(__name__)

VISION_CLASSIFY_PROMPT = """
Analyze this image and return ONLY a JSON object. No markdown, no explanation.

Possible classifications:
1. food — a meal or food item
2. body_progress — a progress photo (front, side, back, or partial body)
3. form_check — exercise form (user explicitly asked or clearly mid-movement)

For food:
{
  "type": "food",
  "description": "brief description of what's in the image",
  "estimated_calories": int_estimate,
  "estimated_protein_grams": float_estimate,
  "estimated_carbs_grams": float_estimate,
  "estimated_fats_grams": float_estimate,
  "meal_type": "breakfast|lunch|dinner|snack|null"
}

For body_progress:
{
  "type": "body_progress",
  "angle": "front|side|back|unknown"
}

For form_check:
{
  "type": "form_check",
  "exercise": "exercise name if identifiable",
  "feedback": ["specific correction 1", "specific correction 2", "specific correction 3"]
}

Food estimation rules:
- Be realistic. Estimate only what is visible.
- Use protein_grams not protein_g.

Body photo rules:
- Do NOT comment on physique, appearance, size, body fat, or aesthetic.
- Only identify the camera angle.

Form check rules:
- Give 2-3 specific, actionable cues. Not general advice.
"""


async def handle_photo(
    file_bytes: bytes,
    caption: Optional[str] = None,
) -> str:
    import json
    from anthropic import AsyncAnthropic

    b64 = base64.standard_b64encode(file_bytes).decode("utf-8")
    today = date.today()
    photo_uuid = str(uuid.uuid4())

    classify_content = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": b64,
            },
        },
        {
            "type": "text",
            "text": (
                f'User caption: "{caption}". Classify and analyze this image.'
                if caption
                else "Classify and analyze this image."
            ),
        },
    ]

    try:
        client = AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=config.MODEL_VISION,
            max_tokens=config.MAX_TOKENS_VISION,
            system=VISION_CLASSIFY_PROMPT,
            messages=[{"role": "user", "content": classify_content}],
        )
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        result = json.loads(raw)
    except Exception as e:
        logger.error(f"Vision classification failed: {e}")
        return "photo received. couldn't analyze it. try again."

    photo_type = result.get("type", "unknown")
    storage_path = f"{photo_type}/{today}_{photo_uuid}.jpg"
    logger.info(f"vision: classified as {photo_type}, uploading to {storage_path}")
    photo_url = db.upload_photo(storage_path, file_bytes)
    logger.info(f"vision: upload result photo_url={photo_url!r}")

    if photo_type == "food":
        description = result.get("description", "food item")
        estimated_calories = result.get("estimated_calories")
        estimated_protein_grams = result.get("estimated_protein_grams")
        estimated_carbs_grams = result.get("estimated_carbs_grams")
        estimated_fats_grams = result.get("estimated_fats_grams")
        meal_type = result.get("meal_type")

        logger.info(f"vision: logging food {description!r} cal={estimated_calories} prot={estimated_protein_grams}")
        db.log_food(
            date_val=today,
            description=description,
            estimated_calories=estimated_calories,
            estimated_protein_grams=estimated_protein_grams,
            estimated_carbs_grams=estimated_carbs_grams,
            estimated_fats_grams=estimated_fats_grams,
            meal_type=meal_type,
            photo_url=photo_url,
        )

        macro_str = (
            f"~{estimated_calories}cal, {estimated_protein_grams:.0f}g protein"
            if estimated_calories and estimated_protein_grams
            else "macros estimated"
        )
        return f"logged. {description}. {macro_str}. eat the rest of your day around this."

    elif photo_type == "body_progress":
        angle = result.get("angle", "unknown")
        db.log_body_photo(date_val=today, photo_url=photo_url or "", angle=angle)
        return f"logged. {angle} shot stored."

    elif photo_type == "form_check":
        exercise = result.get("exercise", "that exercise")
        feedback = result.get("feedback", [])
        if not feedback:
            return "couldn't get a clear look at the form. send a clearer angle."
        feedback_text = "\n".join(f"- {f}" for f in feedback[:3])
        return f"form check — {exercise}:\n{feedback_text}"

    else:
        return "photo logged. not sure what that was but it's stored."
