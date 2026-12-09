"""Telegram Bot Service for Twitter Saver

First user to send /start becomes the permanent owner.
Owner can send or forward any message containing a Twitter/X URL to save it.
"""

import asyncio
import json
import logging
import os
import re
import threading
from datetime import datetime
from typing import Optional, Callable

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters, ContextTypes
)

from services.xhs_service import XHSService

logger = logging.getLogger(__name__)

OWNER_FILE = os.path.join(os.environ.get('DATA_DIR', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'telegram_owner.json')

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
_bot_thread: Optional[threading.Thread] = None
_bot_running: bool = False
_bot_error: Optional[str] = None
_bot_loop: Optional[asyncio.AbstractEventLoop] = None


# ---------------------------------------------------------------------------
# Owner persistence
# ---------------------------------------------------------------------------

def load_owner() -> Optional[dict]:
    if not os.path.exists(OWNER_FILE):
        return None
    try:
        with open(OWNER_FILE, 'r') as f:
            return json.load(f)
    except Exception:
        return None


def save_owner(user_id: int, username: str, first_name: str = '') -> None:
    with open(OWNER_FILE, 'w') as f:
        json.dump({
            'user_id': user_id,
            'username': username or first_name or str(user_id),
            'registered_at': datetime.now().isoformat()
        }, f, indent=2)


def clear_owner() -> None:
    if os.path.exists(OWNER_FILE):
        os.remove(OWNER_FILE)


# ---------------------------------------------------------------------------
# Public status API (called by Flask routes)
# ---------------------------------------------------------------------------

def get_status() -> dict:
    return {
        'running': _bot_running,
        'error': _bot_error,
        'owner': load_owner(),
    }


# ---------------------------------------------------------------------------
# Universal inbox handlers (all platform decisions live in submission_service)
# ---------------------------------------------------------------------------

def _make_handlers(submit_callback: Callable):
    from services.submission_service import extract_all_urls, parse_tags

    async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        owner = load_owner()
        if owner is None:
            save_owner(user.id, user.username or '', user.first_name or '')
            await update.message.reply_text('👋 Registered as owner. Send URLs to archive. /status shows the queue.')
        elif owner['user_id'] == user.id:
            await update.message.reply_text('👋 Send URLs to archive. /status shows the queue.')
        else:
            logger.warning('Unauthorized Telegram /start from user_id=%s', user.id)

    async def status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        owner = load_owner()
        if owner is None or owner['user_id'] != update.effective_user.id:
            logger.warning('Unauthorized Telegram /status from user_id=%s', update.effective_user.id)
            return
        from app import processing_queue
        await update.message.reply_text(f'📊 Queue: {processing_queue.qsize()} pending task(s)\nFull details at the web UI.')

    async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        owner = load_owner()
        if owner is None or owner['user_id'] != update.effective_user.id:
            logger.warning('Unauthorized Telegram message from user_id=%s', update.effective_user.id)
            return
        text = (update.message.text or update.message.caption or '').strip()
        urls = extract_all_urls(text)
        if not urls:
            await update.message.reply_text('✗ No URL found.')
            return
        tags = parse_tags(text)
        lines = []
        for url in urls:
            try:
                result = await asyncio.to_thread(submit_callback, url, tags=tags)
                if not result.get('success'):
                    lines.append('✗ Unsupported URL')
                elif result.get('duplicate'):
                    lines.append(f"↺ {result['platform']} — Already archived/queued, task #{result['task_id']}")
                else:
                    lines.append(f"✓ {result['platform']} — queued, task #{result['task_id']}")
            except Exception:
                logger.exception('Telegram submission failed')
                lines.append('✗ Submission failed; check server logs')
        await update.message.reply_text('\n'.join(lines))

    return start_handler, status_handler, message_handler

# ---------------------------------------------------------------------------

# Bot runner
# ---------------------------------------------------------------------------

_AVATAR_PATH = os.path.join(os.path.dirname(__file__), '..', 'telegram_avatar.png')


async def _post_init(application: Application) -> None:
    avatar = os.path.normpath(_AVATAR_PATH)
    if os.path.exists(avatar):
        try:
            with open(avatar, 'rb') as f:
                await application.bot.set_my_photo(photo=f)
            logger.info("Telegram bot avatar set")
        except Exception as e:
            logger.warning(f"Could not set bot avatar: {e}")


async def _async_run(token: str, submit_callback: Callable) -> None:
    global _bot_running, _bot_error
    try:
        start_h, status_h, message_h = _make_handlers(submit_callback)
        application = Application.builder().token(token).post_init(_post_init).build()
        application.add_handler(CommandHandler('start', start_h))
        application.add_handler(CommandHandler('status', status_h))
        application.add_handler(
            MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, message_h)
        )
        await application.initialize()
        await application.start()
        await application.updater.start_polling()
        logger.info("Telegram bot polling started")
        # Run until stop_bot() sets _bot_running = False
        while _bot_running:
            await asyncio.sleep(1)
        logger.info("Telegram bot stopping…")
        await application.updater.stop()
        await application.stop()
        await application.shutdown()
    except Exception as e:
        logger.error(f"Telegram bot error: {e}")
        _bot_error = str(e)
    finally:
        _bot_running = False


def _run_in_thread(token: str, submit_callback: Callable) -> None:
    global _bot_running, _bot_error, _bot_loop
    _bot_running = True
    _bot_error = None
    loop = asyncio.new_event_loop()
    _bot_loop = loop
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_async_run(token, submit_callback))
    except Exception as e:
        logger.error(f"Telegram bot thread error: {e}")
        _bot_error = str(e)
    finally:
        _bot_running = False
        _bot_loop = None
        try:
            loop.close()
        except Exception:
            pass


def start_bot(token: str, submit_callback: Callable) -> None:
    """Start the bot in a daemon thread. No-op if already running."""
    global _bot_thread
    if _bot_running and _bot_thread and _bot_thread.is_alive():
        logger.info("Telegram bot already running, skipping start")
        return
    _bot_thread = threading.Thread(
        target=_run_in_thread,
        args=(token, submit_callback),
        daemon=True,
        name='telegram-bot',
    )
    _bot_thread.start()
    logger.info("Telegram bot thread started")


def stop_bot() -> None:
    """Signal the running bot to stop polling."""
    global _bot_running
    if _bot_running:
        _bot_running = False
        logger.info("Telegram bot stop requested")
    else:
        logger.info("Telegram bot is not running, nothing to stop")


def get_bot_status() -> dict:
    """Return bot health snapshot for /api/health."""
    return {
        'token_set': _bot_thread is not None,
        'running': _bot_running and _bot_thread is not None and _bot_thread.is_alive(),
    }
