import argparse
import asyncio

from app.telegram import create_bot, register_webhook, show_webhook_info
from app.config import get_settings
from aiogram.exceptions import TelegramAPIError




async def main() -> None:
    parser = argparse.ArgumentParser()

    _ = parser.add_argument(
        "action",
        choices=["set", "info"],
    )

    args = parser.parse_args()

    settings = get_settings()

    async with create_bot(settings) as bot:
        if args.action == "set":
            await register_webhook(bot, settings)
        elif args.action == "info":
            await show_webhook_info(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TelegramAPIError as exc:
        raise SystemExit(
            f"Telegram API error: {exc.message}"
        )
    except TimeoutError:
        raise SystemExit(
            "Telegram request timed out"
        )