import hashlib
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.filters import Command, CommandStart
from aiogram.types import ErrorEvent, KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo

from .config import settings
from .db import SessionLocal
from .services import claim_bank, claim_work, get_or_create_user, get_stats

logger = logging.getLogger(__name__)
dp = Dispatcher()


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
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Банк"), KeyboardButton(text="Баланс")],
            [KeyboardButton(text="Работать"), KeyboardButton(text="Профиль")],
            [KeyboardButton(text="Открыть LDCoin", web_app=WebAppInfo(url=public_app_url()))],
            [KeyboardButton(text="Панель и статистика", web_app=WebAppInfo(url=public_base_url() + "/"))],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def load_user(message: Message, db):
    if not message.from_user:
        raise ValueError("Не удалось определить Telegram-пользователя")
    return get_or_create_user(db, message.from_user.model_dump(exclude_none=True))


@dp.message(CommandStart(), F.chat.type == "private")
async def start(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        await message.answer(
            f"Добро пожаловать в LDCoin 2.0, {user.first_name or 'пользователь'}!\n"
            "Здесь доступны баланс, банк и работа. Полный интерфейс откроется по кнопке ниже.",
            reply_markup=menu(),
        )


@dp.message(Command("help"), F.chat.type == "private")
async def help_command(message: Message):
    await message.answer(
        "Команды LDCoin:\n"
        "/start — открыть меню\n"
        "/bank — получить награду банка (раз в 3 часа)\n"
        "/balance — проверить баланс\n"
        "/work — получить зарплату\n"
        "/profile — посмотреть профиль\n"
        "Или используй кнопки меню.",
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
            await message.answer(
                f"🏦 Банк начислил тебе {amount} LD Coin.\n"
                f"Баланс: {user.wallet.balance:,} LD".replace(",", " "),
                reply_markup=menu(),
            )
        except ValueError as exc:
            db.rollback()
            await message.answer(str(exc), reply_markup=menu())


@dp.message(Command("balance"), F.chat.type == "private")
@dp.message(F.text.casefold() == "баланс", F.chat.type == "private")
async def balance(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        await message.answer(
            f"💜 Твой баланс: {user.wallet.balance:,} LD Coin".replace(",", " "),
            reply_markup=menu(),
        )


@dp.message(Command("work"), F.chat.type == "private")
@dp.message(F.text.casefold() == "работать", F.chat.type == "private")
async def work(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        try:
            amount = claim_work(db, user)
            db.commit()
            await message.answer(
                f"💼 Смена завершена! Получено {amount:,} LD Coin.".replace(",", " "),
                reply_markup=menu(),
            )
        except ValueError as exc:
            db.rollback()
            await message.answer(str(exc), reply_markup=menu())


@dp.message(Command("profile"), F.chat.type == "private")
@dp.message(F.text.casefold() == "профиль", F.chat.type == "private")
async def profile(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        await message.answer(
            f"👤 {user.profile.display_name or user.first_name}\n"
            f"Уровень: {user.profile.level}\n"
            f"Баланс: {user.wallet.balance:,} LD".replace(",", " "),
            reply_markup=menu(),
        )


@dp.message(Command("stats"), F.chat.type == "private")
async def stats(message: Message):
    if not message.from_user or message.from_user.id != settings.owner_id:
        return
    with SessionLocal() as db:
        data = get_stats(db)
        await message.answer(
            "📊 LDCoin — статистика\n"
            f"Всего пользователей: {data['total_users']}\n"
            f"Активных за сутки: {data['active_today']}\n"
            f"Действий за сутки: {data['events_today']}\n"
            f"Панель: {public_base_url()}/",
            reply_markup=menu(),
        )


@dp.message(F.chat.type == "private")
async def unknown_message(message: Message):
    if message.text and message.text.startswith("/"):
        await message.answer("Неизвестная команда. Напиши /help, чтобы увидеть список команд.", reply_markup=menu())
    elif message.text:
        await message.answer("Пока не распознал сообщение. Используй кнопки меню или /help.", reply_markup=menu())


@dp.errors()
async def log_dispatcher_error(event: ErrorEvent):
    logger.error(
        "Unhandled aiogram update error",
        exc_info=(type(event.exception), event.exception, event.exception.__traceback__),
    )
    message = event.update.message if event.update else None
    if message and message.chat.type == "private":
        try:
            await message.answer("Во время обработки произошла ошибка. Попробуй ещё раз чуть позже.", reply_markup=menu())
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
