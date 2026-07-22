import logging
import os
import random
from typing import Iterable

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

TOKEN = os.getenv("BOT_TOKEN")
DEFAULT_DICE = 6
DICE_OPTIONS = (6, 20, 100)

waiting_users: dict[int, dict[str, int]] = {}


# ========================
# /roll — сразу выбор кубика
# ========================
async def roll(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    keyboard = [
        [
            InlineKeyboardButton(f"d{dice}", callback_data=f"dice_{dice}")
            for dice in DICE_OPTIONS
        ]
    ]

    msg = await update.message.reply_text(
        "🎲 Выбери кубик",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

    waiting_users[update.message.from_user.id] = {
        "chat_id": update.message.chat_id,
        "start_msg_id": msg.message_id,
        "user_start_id": update.message.message_id,
    }


# ========================
# выбор кубика
# ========================
async def select_dice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message or not query.data:
        return

    user_id = query.from_user.id
    user_state = waiting_users.get(user_id)

    if (
        not user_state
        or user_state.get("chat_id") != query.message.chat_id
        or user_state.get("start_msg_id") != query.message.message_id
    ):
        await query.answer(
            "Этот бросок запустил другой пользователь. Используй /roll для своего списка.",
            show_alert=True,
        )
        return

    await query.answer()

    dice = int(query.data.split("_")[1])

    if dice not in DICE_OPTIONS:
        await query.message.reply_text("Неизвестный кубик. Используй /roll заново.")
        return

    msg = await query.message.reply_text(f"✍️ Отправь список (кубик d{dice})")

    user_state.update(
        {
            "dice": dice,
            "msg_id": msg.message_id,
        }
    )


# ========================
# генерация
# ========================
def process_items(items: Iterable[str], dice: int) -> str:
    result = []
    for item in items:
        roll_result = random.randint(1, dice)
        result.append(f"{item} — 🎲 {roll_result}")
    return "\n".join(result)


async def delete_message_safely(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int
) -> None:
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramError as exc:
        logger.info(
            "Could not delete message %s in chat %s: %s", message_id, chat_id, exc
        )


# ========================
# обработка списка
# ========================
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    user_id = update.message.from_user.id

    data = waiting_users.get(user_id)
    if not data or data.get("chat_id") != update.message.chat_id:
        return

    waiting_users.pop(user_id)

    text = update.message.text or ""
    lines = text.split("\n")
    items = [item.strip() for item in lines if item.strip()]

    if not items:
        return

    dice = data.get("dice", DEFAULT_DICE)

    # отправка результата
    await context.bot.send_message(
        chat_id=update.message.chat_id,
        text=process_items(items, dice),
    )

    # удаление сообщений
    try:
        await update.message.delete()
    except TelegramError as exc:
        logger.info(
            "Could not delete user message %s in chat %s: %s",
            update.message.message_id,
            update.message.chat_id,
            exc,
        )

    for key in ("msg_id", "start_msg_id", "user_start_id"):
        message_id = data.get(key)
        if message_id:
            await delete_message_safely(context, update.message.chat_id, message_id)


def build_app():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is required")

    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("roll", roll))
    app.add_handler(CallbackQueryHandler(select_dice, pattern=r"^dice_(6|20|100)$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    return app


# ========================
# запуск
# ========================
if __name__ == "__main__":
    build_app().run_polling()
