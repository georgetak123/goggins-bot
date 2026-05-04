import logging
from datetime import date, timedelta
from telegram import Bot
from bot import db, conversation
import config

logger = logging.getLogger(__name__)


def _count_consecutive_misses() -> int:
    today = date.today()
    start = today - timedelta(days=30)
    logs = db.get_daily_logs(start, today)
    log_map = {l["date"]: l for l in logs}

    misses = 0
    current = today
    while misses <= 30:
        log = log_map.get(str(current))
        if log and log.get("vitamins") and log.get("creatine"):
            break
        misses += 1
        current -= timedelta(days=1)
    return misses


async def run_escalation_check(bot: Bot) -> None:
    today = date.today()
    log = db.get_daily_log(today)

    if log and log.get("vitamins") and log.get("creatine"):
        return

    miss_count = _count_consecutive_misses()
    if miss_count == 0:
        return

    logger.info(f"Escalation: {miss_count} consecutive misses")

    try:
        warning = await conversation.generate_escalation_warning(miss_count)
        await bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=warning)
        db.log_message_sent(str(config.TELEGRAM_CHAT_ID), warning, "escalation_user", 1)
    except Exception as e:
        logger.error(f"Escalation user warning failed: {e}")

    if miss_count < 2:
        return

    if db.get_escalation_count_this_week() >= 1:
        logger.info("Escalation skipped: already sent external escalation this week")
        return

    tier = min(miss_count, 3)
    contacts = db.get_contacts_by_tier(tier)
    if not contacts and tier > 2:
        contacts = db.get_contacts_by_tier(2)
    if not contacts and tier > 1:
        contacts = db.get_contacts_by_tier(1)

    if not contacts:
        logger.warning(f"No contacts found for tier {tier}")
        return

    for contact in contacts[:1]:
        try:
            msg = await conversation.generate_escalation_external(
                miss_count=miss_count,
                user_name=config.USER_NAME,
            )
            await bot.send_message(chat_id=contact["telegram_chat_id"], text=msg)
            db.log_message_sent(contact["telegram_chat_id"], msg, "escalation_external", tier)
            logger.info(f"External escalation sent to {contact['name']} (tier {tier})")
        except Exception as e:
            logger.error(f"External escalation to {contact.get('name')} failed: {e}")
