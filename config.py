import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN: str = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID: int = int(os.environ["TELEGRAM_CHAT_ID"])
SUPABASE_URL: str = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_KEY: str = os.environ["SUPABASE_SERVICE_KEY"]
ANTHROPIC_API_KEY: str = os.environ["ANTHROPIC_API_KEY"]
TIMEZONE: str = os.environ.get("TIMEZONE", "America/New_York")
USER_NAME: str = os.environ.get("USER_NAME", "George")

MODEL_CONVERSATION: str = "claude-sonnet-4-5"
MODEL_VISION: str = "claude-sonnet-4-5"
MODEL_PARSER: str = "claude-sonnet-4-5"

MAX_TOKENS_LOG_ACK: int = 120
MAX_TOKENS_GYM_ACK: int = 80
MAX_TOKENS_PR: int = 100
MAX_TOKENS_SCHEDULED: int = 450
MAX_TOKENS_STATUS: int = 700
MAX_TOKENS_PARSER: int = 1200
MAX_TOKENS_VISION: int = 400
MAX_TOKENS_ESCALATION: int = 200

PHOTO_BUCKET: str = "photos"
ESCALATION_COOLDOWN_DAYS: int = 7
FREEZE_LIMIT_PER_MONTH: int = 1
