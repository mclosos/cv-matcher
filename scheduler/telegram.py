"""
scheduler/telegram.py
══════════════════════════════════════════════════════════════════
Thin async wrapper around python-telegram-bot v20+.

Usage:
    from scheduler.telegram import send_jobs, validate_bot

    ok, err = validate_bot(token, chat_id)
    await send_jobs(token, chat_id, jobs)
"""

import asyncio
import logging
from typing import Optional

log = logging.getLogger(__name__)


def _bot_available() -> bool:
    try:
        import telegram  # noqa
        return True
    except ImportError:
        return False


def validate_bot_sync(token: str, chat_id: str) -> tuple[bool, str]:
    """
    Synchronously validate a Telegram bot token + chat_id.
    Returns (ok: bool, error_message: str).
    """
    if not _bot_available():
        return False, "python-telegram-bot not installed. Run: pip install python-telegram-bot"

    if not token or not token.strip():
        return False, "Bot token is required"
    if not chat_id or not chat_id.strip():
        return False, "Chat ID is required"

    async def _check():
        from telegram import Bot
        from telegram.error import TelegramError, InvalidToken
        try:
            bot  = Bot(token=token.strip())
            info = await bot.get_me()
            # Try to send a test getUpdates (doesn't send message, just validates chat)
            try:
                chat = await bot.get_chat(chat_id.strip())
                return True, f"✓ Connected to @{info.username} · chat: {chat.title or chat_id}"
            except TelegramError as e:
                return False, f"Bot token OK, but chat_id invalid: {e}"
        except InvalidToken:
            return False, "Invalid bot token"
        except TelegramError as e:
            return False, f"Telegram error: {e}"
        except Exception as e:
            return False, f"Connection error: {e}"

    return asyncio.run(_check())


def send_jobs_sync(token: str, chat_id: str, jobs: list[dict], task_label: str = "CV Match") -> tuple[bool, str]:
    """
    Send a formatted list of top matching jobs via Telegram.
    Returns (ok: bool, error_or_info: str).
    """
    if not _bot_available():
        return False, "python-telegram-bot not installed"

    async def _send():
        from telegram import Bot
        from telegram.error import TelegramError
        from telegram.constants import ParseMode

        if not jobs:
            text = (
                f"🔍 *{task_label}* — scheduled search complete\n\n"
                "No new matching jobs found since last run."
            )
        else:
            lines = [f"🔍 *{task_label}* — top {len(jobs)} new matches:\n"]
            for i, job in enumerate(jobs, 1):
                title   = job.get("title", "Unknown")
                url     = job.get("url", "")
                company = job.get("company", "")
                score   = job.get("score", 0)
                loc     = job.get("location", "")
                meta    = " · ".join(filter(None, [company, loc]))
                lines.append(
                    f"{i}\\. [{_esc(title)}]({url})"
                    + (f"\n   _{_esc(meta)}_ · {score}% match" if meta else f" · {score}%")
                )
            text = "\n".join(lines)

        try:
            bot = Bot(token=token.strip())
            await bot.send_message(
                chat_id     = chat_id.strip(),
                text        = text,
                parse_mode  = ParseMode.MARKDOWN_V2,
                disable_web_page_preview = True,
            )
            return True, f"Sent {len(jobs)} jobs to Telegram"
        except TelegramError as e:
            return False, f"Telegram send error: {e}"

    return asyncio.run(_send())


def _esc(text: str) -> str:
    """Escape MarkdownV2 special characters."""
    SPECIAL = r"\_*[]()~`>#+-=|{}.!"
    return "".join(f"\\{c}" if c in SPECIAL else c for c in str(text))
