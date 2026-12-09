import hashlib
import logging
import os
import random
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.filters import Command, CommandStart
from sqlalchemy import select, func
from .models import User, Wallet, InventoryItem, UsageEvent, Pet, WorkState
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from .config import settings
from .db import SessionLocal
from .services import JOBS, claim_bank, claim_work, get_or_create_user, get_stats, is_admin_id, transfer, utcnow, credit, ensure_system_wallet, post_transaction, log_event

logger = logging.getLogger(__name__)
dp = Dispatcher()


SEASONS = {
    "winter": {
        "months": (12, 1, 2),
        "ornament": "✧ ───── ❄ ───── ✧",
        "footer": "Пусть удача согревает даже в самые холодные дни.",
    },
    "spring": {
        "months": (3, 4, 5),
        "ornament": "✿ ───── ❀ ───── ✿",
        "footer": "Время новых начинаний и приятных открытий.",
    },
    "summer": {
        "months": (6, 7, 8),
        "ornament": "☼ ───── ✦ ───── ☼",
        "footer": "Пусть лето будет ярким, а награды — щедрыми.",
    },
    "autumn": {
        "months": (9, 10, 11),
        "ornament": "🍁 ───── ✧ ───── 🍁",
        "footer": "Собирай плоды своих усилий и копи достижения.",
    },
}


def season_for_month(month: int | None = None) -> dict:
    """Return the automatic Northern Hemisphere season for a calendar month."""
    current_month = month or datetime.now().month
    for season in SEASONS.values():
        if current_month in season["months"]:
            return season
    raise ValueError("Месяц должен быть числом от 1 до 12")


def seasonal_message(title: str, body: str, month: int | None = None) -> str:
    """Apply the current season's visual message frame."""
    season = season_for_month(month)
    return (
        f"{season['ornament']}\n\n"
        f"{title}\n\n"
        f"{body}\n\n"
        f"{season['footer']}\n"
        f"{season['ornament']}"
    )


def public_base_url() -> str:
    """Prefer the configured HTTPS domain; otherwise use Render's service URL."""
    configured = settings.webapp_url.rstrip("/")
    if configured.startswith("https://"):
        return configured
    return (os.getenv("RENDER_EXTERNAL_URL") or configured or "http://localhost:8000").rstrip("/")


def public_app_url() -> str:
    return public_base_url() + "/app"


def webhook_secret() -> str:
    # Telegram accepts a stable 1-256 character secret token.
    return hashlib.sha256(settings.bot_token.encode()).hexdigest()


def menu():
    """Native Telegram menu; all actions run in the bot against the shared database."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Главная", callback_data="nav:home"),
         InlineKeyboardButton(text="🎮 Игры", callback_data="nav:games")],
        [InlineKeyboardButton(text="📦 Каталог", callback_data="nav:catalog"),
         InlineKeyboardButton(text="💸 Переводы", callback_data="nav:transfers")],
        [InlineKeyboardButton(text="👤 Профиль", callback_data="nav:profile"),
         InlineKeyboardButton(text="💼 Работа", callback_data="nav:jobs")],
    ])


def game_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎰 Слот", callback_data="game:slot"),
         InlineKeyboardButton(text="🎲 Кубик", callback_data="game:dice")],
        [InlineKeyboardButton(text="🪙 Монетка", callback_data="game:coin"),
         InlineKeyboardButton(text="🎯 Дартс", callback_data="game:darts")],
        [InlineKeyboardButton(text="🃏 Угадай число", callback_data="game:guess")],
    ])


def egg_menu():
    eggs = [("ordinary","🥚 Обычное · 1 000"),("ocean","🌊 Морское · 30 000"),
            ("tropical","🌴 Тропическое · 60 000"),("mystic","🌙 Мистическое · 150 000"),
            ("legendary","💎 Легендарное · 500 000"),("divine","👑 Божественное · 1 000 000"),
            ("cursed","🕯️ Проклятое · 10 000")]
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data="egg:"+key)] for key,label in eggs
    ])


def load_user(message: Message, db):
    if not message.from_user:
        raise ValueError("Не удалось определить Telegram-пользователя")
    return get_or_create_user(db, message.from_user.model_dump(exclude_none=True))


def load_callback_user(callback: CallbackQuery, db):
    return get_or_create_user(db, callback.from_user.model_dump(exclude_none=True))


@dp.message(CommandStart(), F.chat.type == "private")
async def start(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        name = user.first_name or "пользователь"
        # Remove the persistent keyboard left by older bot versions.
        await message.answer("Меню обновлено.", reply_markup=ReplyKeyboardRemove())
        await message.answer(
            seasonal_message(
                f"Добро пожаловать в LDCoin 2.0, {name}!",
                "Выбирай действие на кнопках под этим сообщением.\n"
                "Баланс и покупки синхронизируются с Mini App через общую базу.",
            ),
            reply_markup=menu(),
        )


@dp.message(Command("help"), F.chat.type == "private")
async def help_command(message: Message):
    await message.answer(
        seasonal_message(
            "Команды LDCoin",
            "/start — открыть меню\n"
            "/bank — получить награду банка (раз в 3 часа)\n"
            "/balance — проверить баланс\n"
            "/work — получить зарплату\n"
            "/profile — посмотреть профиль\n"
            "Также можно использовать кнопки под сообщением.",
        ),
        reply_markup=menu(),
    )


@dp.message(Command("bank"), F.chat.type == "private")
@dp.message(F.text.casefold() == "банк", F.chat.type == "private")
async def bank(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        try:
            amount = claim_bank(db, user)
            db.commit()
            body = f"Начислено: {amount} LD Coin.\nБаланс: {user.wallet.balance:,} LD".replace(",", " ")
            await message.answer(seasonal_message("🏦 Банк", body), reply_markup=menu())
        except ValueError as exc:
            db.rollback()
            await message.answer(seasonal_message("Банк пока недоступен", str(exc)), reply_markup=menu())


@dp.message(Command("balance"), F.chat.type == "private")
@dp.message(F.text.casefold() == "баланс", F.chat.type == "private")
async def balance(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        body = f"Твой баланс: {user.wallet.balance:,} LD Coin".replace(",", " ")
        await message.answer(seasonal_message("💜 Кошелёк", body), reply_markup=menu())


@dp.message(Command("work"), F.chat.type == "private")
@dp.message(F.text.casefold() == "работать", F.chat.type == "private")
async def work(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        try:
            amount = claim_work(db, user)
            db.commit()
            await message.answer(
                seasonal_message("💼 Рабочая смена завершена", f"Получено: {amount:,} LD Coin".replace(",", " ")),
                reply_markup=menu(),
            )
        except ValueError as exc:
            db.rollback()
            await message.answer(seasonal_message("Смена пока недоступна", str(exc)), reply_markup=menu())


@dp.message(Command("profile"), F.chat.type == "private")
@dp.message(F.text.casefold() == "профиль", F.chat.type == "private")
async def profile(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        rank = (db.scalar(select(func.count(User.id)).join(Wallet, Wallet.user_id == User.id)
            .where(Wallet.balance > user.wallet.balance, User.status == "active")) or 0) + 1
        games = db.scalar(select(func.count(UsageEvent.id)).where(
            UsageEvent.user_id == user.id, UsageEvent.event_type.like("game_%"))) or 0
        items = db.scalars(select(InventoryItem).where(InventoryItem.user_id == user.id)).all()
        owned = "\n".join(f"• {item.name} ×{item.quantity}" for item in items) or "Пока нет покупок."
        body = (
            f"Username: @{user.username or 'не указан'}\n"
            f"Баланс: {user.wallet.balance:,} LDCoin\n"
            f"Место в топе: #{rank}\n"
            f"Сыграно игр: {games}\n"
            f"Покупки:\n{owned}"
        ).replace(",", " ")
        await message.answer(
            seasonal_message(f"👤 {user.profile.display_name or user.first_name}", body),
            reply_markup=menu(),
        )


@dp.callback_query(F.data.startswith("menu:"))
async def menu_callback(callback: CallbackQuery):
    action = (callback.data or "").partition(":")[2]
    await callback.answer()
    if not callback.message:
        return

    with SessionLocal() as db:
        user = load_callback_user(callback, db)
        try:
            if action == "bank":
                amount = claim_bank(db, user)
                db.commit()
                body = f"Начислено: {amount} LD Coin.\nБаланс: {user.wallet.balance:,} LD".replace(",", " ")
                title = "🏦 Банк"
            elif action == "balance":
                db.commit()
                body = f"Твой баланс: {user.wallet.balance:,} LD Coin".replace(",", " ")
                title = "💜 Кошелёк"
            elif action == "work":
                amount = claim_work(db, user)
                db.commit()
                body = f"Получено: {amount:,} LD Coin".replace(",", " ")
                title = "💼 Рабочая смена завершена"
            elif action == "profile":
                db.commit()
                body = (
                    f"Уровень: {user.profile.level}\n"
                    f"Баланс: {user.wallet.balance:,} LD".replace(",", " ")
                )
                title = f"👤 {user.profile.display_name or user.first_name}"
            else:
                return
            await callback.message.answer(seasonal_message(title, body), reply_markup=menu())
        except ValueError as exc:
            db.rollback()
            title = "Действие пока недоступно"
            await callback.message.answer(seasonal_message(title, str(exc)), reply_markup=menu())




@dp.message(Command("transfer"), F.chat.type == "private")
async def transfer_command(message: Message):
    parts = (message.text or "").split()
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer("Формат: /transfer TELEGRAM_ID СУММА")
        return
    with SessionLocal() as db:
        sender = load_user(message, db)
        recipient = db.scalar(select(User).where(User.telegram_id == int(parts[1])))
        if recipient is None:
            await message.answer("Получатель ещё не зарегистрирован в LDCoin.")
            return
        try:
            transfer(db, sender, recipient, int(parts[2]))
            db.commit()
            await message.answer(seasonal_message("💸 Перевод выполнен", f"Отправлено: {int(parts[2]):,} LDCoin.\nТекущий баланс: {sender.wallet.balance:,} LDCoin.".replace(",", " ")), reply_markup=menu())
        except ValueError as exc:
            db.rollback()
            await message.answer(seasonal_message("Перевод не выполнен", str(exc)), reply_markup=menu())


@dp.message(Command("top"), F.chat.type == "private")
@dp.message(F.text.casefold() == "топ", F.chat.type == "private")
async def top_players(message: Message):
    with SessionLocal() as db:
        rows = db.execute(select(User, Wallet.balance).join(Wallet, Wallet.user_id == User.id)
            .where(User.status == "active").order_by(Wallet.balance.desc(), User.created_at.asc()).limit(10)).all()
        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for index, (member, balance_value) in enumerate(rows, 1):
            label = "@" + member.username if member.username else (member.first_name or "Игрок")
            place = medals[index-1] if index <= 3 else str(index) + "."
            lines.append(f"{place} {label} — {balance_value:,} 🪙".replace(",", " "))
        await message.answer(seasonal_message("🏆 Топ игроков", "\n".join(lines) or "Пока нет игроков."), reply_markup=menu())


@dp.message(Command("games"), F.chat.type == "private")
@dp.message(F.text.casefold() == "игры", F.chat.type == "private")
async def games_command(message: Message):
    await message.answer(seasonal_message("🎮 Игры LDCoin", "Открой Mini App, чтобы сыграть в слот, кубик, монетку, дартс или угадай число. Игры дают небольшие награды без ставок и потери монет."), reply_markup=menu())


@dp.message(Command("catalog"), F.chat.type == "private")
@dp.message(F.text.casefold() == "каталог", F.chat.type == "private")
async def catalog_command(message: Message):
    await message.answer(seasonal_message("📦 Каталог LDCoin", "Яйца, питомцы и товары доступны в разделе «Каталог» Mini App."), reply_markup=menu())



@dp.message(Command("admin"), F.chat.type == "private")
async def admin_panel(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await message.answer("Эта панель доступна только владельцу и администраторам.")
        return
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚙ Открыть админ-панель", web_app=WebAppInfo(url=public_app_url() + "?section=admin"))
    ]])
    await message.answer(seasonal_message("⚙ Админ-панель", "Управление балансами, каталогом, пользователями и статистикой."), reply_markup=keyboard)


@dp.message(Command("stats"), F.chat.type == "private")
async def stats(message: Message):
    if not message.from_user or message.from_user.id != settings.owner_id:
        return
    with SessionLocal() as db:
        data = get_stats(db)
        body = (
            f"Всего пользователей: {data['total_users']}\n"
            f"Активных за сутки: {data['active_today']}\n"
            f"Действий за сутки: {data['events_today']}\n"
            f"Панель: {public_base_url()}/"
        )
        await message.answer(seasonal_message("📊 LDCoin — статистика", body), reply_markup=menu())


@dp.message(F.chat.type == "private")
async def unknown_message(message: Message):
    if message.text and message.text.startswith("/"):
        body = "Неизвестная команда. Напиши /help, чтобы увидеть список команд."
    elif message.text:
        body = "Пока не распознал сообщение. Используй кнопки под сообщением или /help."
    else:
        return
    await message.answer(seasonal_message("Неизвестное действие", body), reply_markup=menu())


@dp.errors()
async def log_dispatcher_error(event: ErrorEvent):
    logger.error(
        "Unhandled aiogram update error",
        exc_info=(type(event.exception), event.exception, event.exception.__traceback__),
    )
    message = event.update.message if event.update else None
    if message and message.chat.type == "private":
        try:
            await message.answer(
                seasonal_message("Произошла ошибка", "Попробуй ещё раз чуть позже."),
                reply_markup=menu(),
            )
        except Exception:
            logger.exception("Could not send an error notice to the Telegram user")
    return True


async def configure_webhook(bot: Bot):
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN не задан в Render Environment")
    base_url = public_base_url()
    if not base_url.startswith("https://"):
        raise RuntimeError("Укажи HTTPS в WEBAPP_URL или используй публичный RENDER_EXTERNAL_URL")
    try:
        identity = await bot.get_me()
    except TelegramUnauthorizedError as exc:
        raise RuntimeError("Telegram отклонил BOT_TOKEN. Проверь токен в Render Environment.") from exc

    webhook_url = base_url + "/telegram/webhook"
    await bot.set_webhook(
        url=webhook_url,
        secret_token=webhook_secret(),
        allowed_updates=dp.resolve_used_update_types(),
        drop_pending_updates=False,
    )
    info = await bot.get_webhook_info()
    logger.info("Telegram bot authorized: @%s (id=%s)", identity.username, identity.id)
    logger.info("Telegram webhook active: %s; pending updates: %s", info.url, info.pending_update_count)
    if info.last_error_message:
        logger.warning("Telegram reports last webhook error: %s", info.last_error_message)
