import logging
from telegram.ext import Application, MessageHandler, CommandHandler, filters
from bot import handlers, scheduler
import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def _post_init(app: Application) -> None:
    scheduler.setup_scheduler(app)
    logger.info(f"Bot started. Timezone: {config.TIMEZONE}. User: {config.USER_NAME}")


def main() -> None:
    app = (
        Application.builder()
        .token(config.TELEGRAM_BOT_TOKEN)
        .post_init(_post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", handlers.handle_start))
    app.add_handler(CommandHandler("status", handlers.handle_status))
    app.add_handler(CommandHandler("freeze", handlers.handle_freeze))
    app.add_handler(CommandHandler("test_morning", handlers.handle_test_morning))
    app.add_handler(CommandHandler("test_evening", handlers.handle_test_evening))
    app.add_handler(CommandHandler("add_contact", handlers.handle_add_contact))
    app.add_handler(CommandHandler("goal", handlers.handle_goal))
    app.add_handler(CommandHandler("gym_status", handlers.handle_gym_status))
    app.add_handler(CommandHandler("cancel_gym", handlers.handle_cancel_gym))
    app.add_handler(CommandHandler("crm", handlers.handle_crm))
    app.add_handler(MessageHandler(filters.PHOTO, handlers.handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.handle_message))

    logger.info("Starting polling...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
