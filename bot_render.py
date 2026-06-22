# -*- coding: utf-8 -*-
"""
Telegram bot for Render.com deployment.
Uses a health check endpoint to prevent sleeping + polling for Telegram updates.
"""
import os
import asyncio
import logging
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

from scrapers import (
    build_gold18_message,
    should_auto_post,
    _jalali_str,
    fetch_nobitex,
    fetch_tabdeal,
    _to_toman_str,
    _price_indicator_emoji,
)

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "@talapric")
AUTO_POST_INTERVAL_MIN = int(os.environ.get("AUTO_POST_INTERVAL_MIN", "10"))
PORT = int(os.environ.get("PORT", "8080"))


# ──────────────────────────────────────────────
# Health check server (keeps Render awake)
# ──────────────────────────────────────────────
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass  # suppress logs


def start_health_server():
    server = HTTPServer(("0.0.0.0", PORT), HealthHandler)
    server.serve_forever()


# ──────────────────────────────────────────────
# Bot handlers
# ──────────────────────────────────────────────
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "سلام! 👋\n"
        "به ربات قیمت طلا و سکه خوش آمدید.\n\n"
        "📌 <b>دستورات:</b>\n"
        "🟡 /gold — قیمت طلای ۱۸ عیار از ۵ منبع\n"
        "💵 /usdt — قیمت تتر از نوبیتکس و تبدیل\n"
        "📈 /chatid — نمایش اطلاعات گفتگو\n\n"
        "ربات هر ۱۰ دقیقه قیمت‌ها رو در کانال ارسال می‌کنه."
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_gold(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ در حال دریافت قیمت‌ها...")
    loop = asyncio.get_running_loop()
    text = await loop.run_in_executor(None, build_gold18_message)
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_usdt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ در حال دریافت قیمت تتر...")
    loop = asyncio.get_running_loop()

    def _build():
        from datetime import datetime
        now = datetime.now()
        date_str = _jalali_str()
        time_str = now.strftime("%H:%M:%S")
        usdt_sources = [fetch_nobitex(), fetch_tabdeal()]
        lines = [
            f"📅 {date_str}  ⏰ {time_str}",
            "🪙 <b>قیمت تتر (USDT)</b>",
            "",
        ]
        for src in usdt_sources:
            price_str = _to_toman_str(src.get("price"))
            if price_str:
                ind = _price_indicator_emoji("usdt_" + src['name'], src.get("price"))
                lines.append(f"🔹 <b>{src['name']}</b>  :  {price_str}{ind}")
            else:
                lines.append(f"🔹 <b>{src['name']}</b>  :  ❌ دریافت نشد")
        return "\n".join(lines)

    text = await loop.run_in_executor(None, _build)
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_chatid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    await update.message.reply_text(
        f"chat_id: <code>{chat.id}</code>\ntype: {chat.type}",
        parse_mode=ParseMode.HTML,
    )


async def post_gold18(context: ContextTypes.DEFAULT_TYPE):
    if not should_auto_post():
        logger.info("Auto-post skipped (not time yet)")
        return
    loop = asyncio.get_running_loop()
    text = await loop.run_in_executor(None, build_gold18_message)
    try:
        await context.bot.send_message(
            chat_id=context.job.chat_id, text=text, parse_mode=ParseMode.HTML,
        )
        logger.info("Auto-post sent to %s", context.job.chat_id)
    except Exception as exc:
        logger.error("Auto-post failed: %s", exc)


def main():
    # Start health check server in background thread
    threading.Thread(target=start_health_server, daemon=True).start()
    logger.info("Health check server started on port %s", PORT)

    # Start Telegram bot
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("gold", cmd_gold))
    app.add_handler(CommandHandler("usdt", cmd_usdt))
    app.add_handler(CommandHandler("chatid", cmd_chatid))

    logger.info("Job queue available: %s", app.job_queue is not None)

    if AUTO_POST_INTERVAL_MIN > 0 and app.job_queue is not None:
        app.job_queue.run_repeating(
            post_gold18,
            interval=AUTO_POST_INTERVAL_MIN * 60,
            first=5,
            chat_id=TELEGRAM_CHAT_ID,
            name="auto_post",
        )
        logger.info("Auto-post every %d min -> %s", AUTO_POST_INTERVAL_MIN, TELEGRAM_CHAT_ID)
    else:
        logger.warning("Auto-post DISABLED (interval=%d, job_queue=%s)", AUTO_POST_INTERVAL_MIN, app.job_queue is not None)

    logger.info("Telegram bot started -> %s", TELEGRAM_CHAT_ID)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
