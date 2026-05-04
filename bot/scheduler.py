import calendar
import datetime
import logging
import pytz
from telegram.ext import Application, ContextTypes
from bot import conversation, escalation, analytics, db
import config

logger = logging.getLogger(__name__)

_TZ = pytz.timezone(config.TIMEZONE)


def _t(hour: int, minute: int = 0) -> datetime.time:
    return datetime.time(hour, minute, tzinfo=_TZ)


def setup_scheduler(app: Application) -> None:
    jq = app.job_queue

    # Daily jobs — days=(0,1,2,3,4,5,6) means every day (PTB default)
    jq.run_daily(_morning_job, time=_t(8, 0), name="morning")
    jq.run_daily(_midday_job, time=_t(13, 0), name="midday")
    jq.run_daily(_afternoon_job, time=_t(16, 0), name="afternoon")
    jq.run_daily(_evening_job, time=_t(21, 0), name="evening")
    jq.run_daily(_escalation_job, time=_t(23, 30), name="escalation")

    # Monday = 0, Sunday = 6 in PTB's day indexing
    jq.run_daily(_weekly_start_job, time=_t(7, 0), days=(0,), name="weekly_start")
    jq.run_daily(_weekly_recap_job, time=_t(21, 30), days=(6,), name="weekly_recap")
    jq.run_daily(_photo_prompt_job, time=_t(8, 0), days=(6,), name="photo_prompt")

    # Monthly start: 1st of month at 7am
    jq.run_monthly(_monthly_start_job, when=_t(7, 0), day=1, name="monthly_start")
    # Monthly recap: last day of month at 9:30pm (checked daily)
    jq.run_daily(_monthly_recap_check_job, time=_t(21, 30), name="monthly_recap_check")

    logger.info("Scheduler configured — registered jobs:")
    for job in jq.jobs():
        next_run = getattr(job, "next_t", None)
        logger.info(f"  {job.name}: next={next_run}")


async def _send(bot, text: str, category: str) -> None:
    await bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=text)
    db.log_message_sent(str(config.TELEGRAM_CHAT_ID), text, category, None)


async def _morning_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        msg = await conversation.generate_scheduled_message("PERSONA_MORNING")
        await _send(context.bot, msg, "morning")
    except Exception as e:
        logger.error(f"Morning job failed: {e}")


async def _midday_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        msg = await conversation.generate_scheduled_message("PERSONA_MIDDAY")
        await _send(context.bot, msg, "midday")
    except Exception as e:
        logger.error(f"Midday job failed: {e}")


async def _afternoon_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        msg = await conversation.generate_scheduled_message("PERSONA_AFTERNOON")
        await _send(context.bot, msg, "afternoon")
    except Exception as e:
        logger.error(f"Afternoon job failed: {e}")


async def _evening_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        end = datetime.date.today()
        start = end - datetime.timedelta(days=6)
        week_vol = analytics.total_gym_volume(start, end)
        extra = f"total gym volume this week so far: {week_vol:,.0f}lbs"
        msg = await conversation.generate_scheduled_message("PERSONA_EVENING", extra_data=extra)
        await _send(context.bot, msg, "evening")
    except Exception as e:
        logger.error(f"Evening job failed: {e}")


async def _escalation_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        await escalation.run_escalation_check(context.bot)
    except Exception as e:
        logger.error(f"Escalation job failed: {e}")


async def _weekly_start_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        last_week = analytics.week_summary_text(7)
        msg = await conversation.generate_scheduled_message(
            "PERSONA_WEEKLY_START",
            extra_data=f"Last week stats:\n{last_week}",
        )
        await _send(context.bot, msg, "weekly_start")
    except Exception as e:
        logger.error(f"Weekly start job failed: {e}")


async def _weekly_recap_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        week_summary = analytics.week_summary_text(7)
        msg = await conversation.generate_scheduled_message(
            "PERSONA_WEEKLY_RECAP",
            extra_data=week_summary,
        )
        await _send(context.bot, msg, "weekly_recap")
    except Exception as e:
        logger.error(f"Weekly recap job failed: {e}")


async def _photo_prompt_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        await context.bot.send_message(
            chat_id=config.TELEGRAM_CHAT_ID,
            text="weekly pic. front, side, back. now.",
        )
        db.log_message_sent(
            str(config.TELEGRAM_CHAT_ID), "weekly pic. front, side, back. now.", "photo_prompt", None
        )
    except Exception as e:
        logger.error(f"Photo prompt job failed: {e}")


async def _monthly_start_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        last_month = analytics.last_n_days_summary(30)
        extra = (
            f"Last 30 days: protein avg {last_month['avg_protein']:.0f}g, "
            f"supplement days {last_month['supplement_days']}/30, "
            f"alcohol days {last_month['alcohol_days']}/30"
        )
        msg = await conversation.generate_scheduled_message(
            "PERSONA_MONTHLY_START", extra_data=extra
        )
        await _send(context.bot, msg, "monthly_start")
    except Exception as e:
        logger.error(f"Monthly start job failed: {e}")


async def _monthly_recap_check_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    today = datetime.date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    if today.day != last_day:
        return
    try:
        month_summary = analytics.last_n_days_summary(today.day)
        start = today - datetime.timedelta(days=today.day - 1)
        vol = analytics.total_gym_volume(start, today)
        cals = analytics.calisthenics_totals(start, today)
        extra = (
            f"Full month:\n"
            f"protein avg {month_summary['avg_protein']:.0f}g | "
            f"calories avg {month_summary['avg_calories']:.0f} | "
            f"sleep avg {month_summary['avg_sleep']:.1f} | "
            f"supplement days {month_summary['supplement_days']} | "
            f"alcohol days {month_summary['alcohol_days']}\n"
            f"gym volume: {vol:,.0f}lbs\n"
            f"calisthenics: {', '.join(f'{ex}: {r}' for ex, r in cals.items())}"
        )
        msg = await conversation.generate_scheduled_message(
            "PERSONA_MONTHLY_RECAP", extra_data=extra
        )
        await _send(context.bot, msg, "monthly_recap")
    except Exception as e:
        logger.error(f"Monthly recap job failed: {e}")
