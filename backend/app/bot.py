import hashlib
import logging
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.filters import Command, CommandStart
from sqlalchemy import select\n\nfrom .models import User, Wallet\n\nfrom aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
    WebAppInfo,
)

from .config import settings
from .db import SessionLocal
from .services import claim_bank, claim_work, get_or_create_user, get_stats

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
    """Five primary economy sections open the same shared Mini App."""
    base = public_app_url()
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🏠 Главная", web_app=WebAppInfo(url=base + "?section=home")),
             InlineKeyboardButton(text="🎮 Игры", web_app=WebAppInfo(url=base + "?section=games"))],
            [InlineKeyboardButton(text="📦 Каталог", web_app=WebAppInfo(url=base + "?section=catalog")),
             InlineKeyboardButton(text="💸 Переводы", web_app=WebAppInfo(url=base + "?section=transfers"))],
            [InlineKeyboardButton(text="👤 Профиль", web_app=WebAppInfo(url=base + "?section=profile"))],
        ]
    )
