import hashlib
import logging
import os
import random
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramUnauthorizedError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from sqlalchemy import select, func
from .models import User, Wallet, InventoryItem, UsageEvent, Pet, WorkState, ShopItem, CatalogRequest, Notification, BotMessage
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    MenuButtonWebApp,
    WebAppInfo,
)

from .config import settings
from .db import SessionLocal
from .services import JOBS, claim_bank, claim_work, get_or_create_user, get_stats, is_admin_id, transfer, utcnow, credit, ensure_system_wallet, post_transaction, log_event, PET_INCOME_BY_RARITY, PET_RARITY_LABELS, normalize_pet_income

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


MINI_APP_BUILD = "ldc-20261212-catalog-restore-1"


def public_base_url() -> str:
    """Resolve this Render service's URL, unless a custom domain is configured."""
    configured = settings.webapp_url.rstrip("/")
    render_url = (os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")

    # A stale *.onrender.com WEBAPP_URL can keep Telegram opening an older service.
    # Render's own URL always points to the service currently running this code.
    if render_url.startswith("https://") and (
        not configured.startswith("https://") or configured.endswith(".onrender.com")
    ):
        return render_url
    if configured.startswith("https://"):
        return configured
    return render_url or configured or "http://localhost:8000"


def public_app_url() -> str:
    return f"{public_base_url()}/app/?v={MINI_APP_BUILD}"


def webhook_secret() -> str:
    # Telegram accepts a stable 1-256 character secret token.
    return hashlib.sha256(settings.bot_token.encode()).hexdigest()


def bind_keyboard(keyboard, user_id):
    if keyboard is None:
        return None
    rows = []
    for row in keyboard.inline_keyboard:
        new_row = []
        for button in row:
            data = button.callback_data
            if data and '|u' not in data:
                data = data + '|u' + str(user_id)
            new_row.append(InlineKeyboardButton(text=button.text, callback_data=data, url=button.url, web_app=button.web_app))
        rows.append(new_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)

def callback_payload(data: str | None) -> str:
    """Return callback action data without its per-user binding suffix."""
    raw_data = data or ""
    return raw_data.rsplit("|u", 1)[0] if "|u" in raw_data else raw_data


async def callback_owner_check(callback: CallbackQuery):
    data = callback.data or ""
    owner = data.rsplit("|u", 1)[-1] if "|u" in data else ""
    if not owner.isdigit() or int(owner) != callback.from_user.id:
        await callback.answer(
            "Это не твоё меню. Открой собственное командой /start.",
            show_alert=True,
        )
        return False
    # CallbackQuery is a frozen Pydantic model. Never assign to callback.data.
    return True


async def show_user_message(bot, chat_id: int, user_id: int, text: str, reply_markup=None, current_message: Message | None = None, force_new: bool = False):
    """Edit one persistent bot response per Telegram chat and user."""
    with SessionLocal() as db:
        saved = db.get(BotMessage, (chat_id, user_id))
        saved_message_id = saved.message_id if saved else None

    candidates = []
    if not force_new:
        if current_message is not None:
            candidates.append(current_message.message_id)
        if saved_message_id is not None and saved_message_id not in candidates:
            candidates.append(saved_message_id)

    for message_id in candidates:
        try:
            logger.info("Trying to edit saved bot message: chat_id=%s message_id=%s", chat_id, message_id)
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup,
            )
            with SessionLocal() as db:
                row = db.get(BotMessage, (chat_id, user_id))
                if row is None:
                    db.add(BotMessage(chat_id=chat_id, user_id=user_id, message_id=message_id))
                else:
                    row.message_id = message_id
                db.commit()
            logger.info("Existing bot message edited successfully: chat_id=%s message_id=%s", chat_id, message_id)
            return
        except TelegramBadRequest as exc:
            error = str(exc).lower()
            if "message is not modified" in error:
                with SessionLocal() as db:
                    row = db.get(BotMessage, (chat_id, user_id))
                    if row is None:
                        db.add(BotMessage(chat_id=chat_id, user_id=user_id, message_id=message_id))
                    else:
                        row.message_id = message_id
                    db.commit()
                return
            if not any(marker in error for marker in (
                "message to edit not found",
                "message can't be edited",
                "message_id_invalid",
                "there is no text in the message to edit",
            )):
                raise

    print(f"LDCoin diagnostic: sending Telegram reply chat_id={chat_id}", flush=True)
    sent = await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
    print(f"LDCoin diagnostic: Telegram reply sent message_id={sent.message_id}", flush=True)
    logger.info("Sending bot reply: chat_type_id=%s user_message_record_exists=%s", chat_id, saved_message_id is not None)
    logger.info("Bot reply sent successfully: message_id=%s", sent.message_id)
    with SessionLocal() as db:
        row = db.get(BotMessage, (chat_id, user_id))
        if row is None:
            db.add(BotMessage(chat_id=chat_id, user_id=user_id, message_id=sent.message_id))
        else:
            row.message_id = sent.message_id
        db.commit()


async def show_for_message(message: Message, text: str, reply_markup=None, force_new: bool = True):
    if not message.from_user:
        return await message.answer(text, reply_markup=reply_markup)
    return await show_user_message(
        message.bot, message.chat.id, message.from_user.id, text, reply_markup,
        force_new=force_new,
    )


async def show_for_callback(callback: CallbackQuery, text: str, reply_markup=None):
    if not isinstance(callback.message, Message):
        return
    return await show_user_message(
        callback.message.bot,
        callback.message.chat.id,
        callback.from_user.id,
        text,
        reply_markup,
        current_message=callback.message,
    )

def menu(user_id: int | None = None):
    """Native Telegram menu with an admin entry visible only to authorized users."""
    rows = [
        [InlineKeyboardButton(text="🏠 Главная", callback_data="nav:home"),
         InlineKeyboardButton(text="🎮 Игры", callback_data="nav:games")],
        [InlineKeyboardButton(text="📦 Услуги", callback_data="nav:catalog"),
         InlineKeyboardButton(text="🥚 Яйца", callback_data="nav:eggs")],
        [InlineKeyboardButton(text="💸 Переводы", callback_data="nav:transfers"),
         InlineKeyboardButton(text="👤 Профиль", callback_data="nav:profile")],
        [InlineKeyboardButton(text="🐾 Питомцы", callback_data="nav:pets"),
         InlineKeyboardButton(text="💼 Работа", callback_data="nav:jobs")],
        [InlineKeyboardButton(text="🎁 Бонус", callback_data="menu:bank")],
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Вернуться назад", callback_data="nav:home")])
    if user_id is not None and is_admin_id(user_id):
        rows.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin:home")])
    return bind_keyboard(InlineKeyboardMarkup(inline_keyboard=rows), user_id) if user_id is not None else InlineKeyboardMarkup(inline_keyboard=rows)


def private_start_menu(user_id: int):
    """Include a direct launch button so /start always opens this deployed Mini App."""
    base = menu(user_id)
    rows = list(base.inline_keyboard)
    rows.append([
        InlineKeyboardButton(
            text="🌐 Открыть LDCoin",
            web_app=WebAppInfo(url=public_app_url()),
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_keyboard(keyboard=None, user_id: int | None = None):
    """Add navigation shortcuts only when the keyboard does not already contain them."""
    rows = [list(row) for row in keyboard.inline_keyboard] if keyboard else []
    # Buttons are user-bound before this wrapper runs (callback_data ends with |u<ID>).
    # Compare the logical callback payload, not the bound raw value, or duplicates slip through.
    existing_callbacks = {
        callback_payload(button.callback_data)
        for row in rows
        for button in row
        if button.callback_data
    }

    if "nav:home" not in existing_callbacks:
        rows.append([InlineKeyboardButton(text="⬅️ Вернуться назад", callback_data="nav:home")])
        existing_callbacks.add("nav:home")

    if user_id is not None and is_admin_id(user_id) and "admin:home" not in existing_callbacks:
        rows.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin:home")])

    return bind_keyboard(InlineKeyboardMarkup(inline_keyboard=rows), user_id) if user_id is not None else InlineKeyboardMarkup(inline_keyboard=rows)


def game_menu(user_id: int | None = None):
    rows = [
        [InlineKeyboardButton(text="🎰 Слот", callback_data="game:slot"),
         InlineKeyboardButton(text="🎲 Кубик", callback_data="game:dice")],
        [InlineKeyboardButton(text="🪙 Монетка", callback_data="game:coin"),
         InlineKeyboardButton(text="🎯 Дартс", callback_data="game:darts")],
        [InlineKeyboardButton(text="🃏 Угадай число", callback_data="game:guess")],
        [InlineKeyboardButton(text="⬅️ Вернуться назад", callback_data="nav:home")],
    ]
    if user_id is not None and is_admin_id(user_id):
        rows.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin:home")])
    return bind_keyboard(InlineKeyboardMarkup(inline_keyboard=rows), user_id) if user_id is not None else InlineKeyboardMarkup(inline_keyboard=rows)


def egg_menu(user_id: int | None = None):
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
    print("LDCoin diagnostic: private /start handler entered", flush=True)
    logger.info("Private /start handler entered")
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        name = user.first_name or "пользователь"

    # /start always creates a fresh visible menu instead of editing an old
    # BotMessage record that may point to a stale or buried message.
    logger.info("Sending a fresh private /start menu: chat_id=%s user_id=%s", message.chat.id, message.from_user.id)
    await show_for_message(
        message,
        seasonal_message(
            f"Добро пожаловать в LDCoin 2.0, {name}!",
            "Выбирай действие на кнопках под этим сообщением.\n"
            "Баланс и покупки синхронизируются с Mini App через общую базу.",
        ),
        reply_markup=private_start_menu(message.from_user.id),
        force_new=True,
    )


@dp.message(CommandStart(), F.chat.type.in_({"group", "supergroup"}))
async def group_start(message: Message):
    if not message.from_user:
        return
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        name = user.first_name or "пользователь"

    # В группе /start открывает такое же основное меню, как и в личке.
    # Web App-кнопку оставляем только для личного чата Telegram.
    await show_for_message(
        message,
        seasonal_message(
            f"Добро пожаловать в LDCoin 2.0, {name}!",
            "Выбирай действие на кнопках под этим сообщением.\n"
            "Баланс и покупки синхронизируются с Mini App через общую базу.",
        ),
        reply_markup=menu(message.from_user.id),
        force_new=True,
    )


@dp.message(Command("help"))
async def help_command(message: Message):
    await show_for_message(message, 
        seasonal_message(
            "Команды LDCoin",
            "/start — открыть меню\n"
            "/bank — получить награду банка (раз в 3 часа)\n"
            "/balance — проверить баланс\n"
            "/work — получить зарплату\n"
            "/profile — посмотреть профиль\n"
            "Также можно использовать кнопки под сообщением.",
        ),
        reply_markup=menu(message.from_user.id if message.from_user else None),
    )


@dp.message(Command("bank"))
@dp.message(F.text.casefold() == "банк")
async def bank(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        try:
            amount = claim_bank(db, user)
            db.commit()
            body = f"Начислено: {amount} LD Coin.\nБаланс: {user.wallet.balance:,} LD".replace(",", " ")
            await show_for_message(message, seasonal_message("🏦 Банк", body), reply_markup=menu(user.telegram_id))
        except ValueError as exc:
            db.rollback()
            await show_for_message(message, seasonal_message("Банк пока недоступен", str(exc)), reply_markup=menu(user.telegram_id))


@dp.message(Command("balance"))
@dp.message(F.text.casefold() == "баланс")
async def balance(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        db.commit()
        body = f"Твой баланс: {user.wallet.balance:,} LD Coin".replace(",", " ")
        await show_for_message(message, seasonal_message("💜 Кошелёк", body), reply_markup=menu(message.from_user.id if message.from_user else None))


@dp.message(Command("work"))
@dp.message(F.text.casefold() == "работать")
async def work(message: Message):
    with SessionLocal() as db:
        user = load_user(message, db)
        try:
            amount = claim_work(db, user)
            db.commit()
            await show_for_message(message, 
                seasonal_message("💼 Рабочая смена завершена", f"Получено: {amount:,} LD Coin".replace(",", " ")),
                reply_markup=menu(message.from_user.id if message.from_user else None),
            )
        except ValueError as exc:
            db.rollback()
            await show_for_message(message, seasonal_message("Смена пока недоступна", str(exc)), reply_markup=menu(message.from_user.id if message.from_user else None))


@dp.message(Command("profile"))
@dp.message(F.text.casefold() == "профиль")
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
        await show_for_message(message, 
            seasonal_message(f"👤 {user.profile.display_name or user.first_name}", body),
            reply_markup=menu(message.from_user.id if message.from_user else None),
        )


@dp.callback_query(F.data.startswith("menu:"))
async def menu_callback(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    action = callback_payload(callback.data).partition(":")[2]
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
            await show_for_callback(callback, seasonal_message(title, body), reply_markup=menu(callback.from_user.id))
        except ValueError as exc:
            db.rollback()
            title = "Действие пока недоступно"
            await show_for_callback(callback, seasonal_message(title, str(exc)), reply_markup=menu(callback.from_user.id))





@dp.callback_query(F.data.startswith("nav:"))
async def native_navigation(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    section=callback_payload(callback.data).split(":",1)[1]
    await callback.answer()
    if not callback.message: return
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        if user.status!="active":
            await show_for_callback(callback, "Доступ к LDCoin ограничен.")
            return
        if section=="home":
            rows=db.execute(select(User,Wallet.balance).join(Wallet,Wallet.user_id==User.id)
                .where(User.status=="active").order_by(Wallet.balance.desc()).limit(10)).all()
            lines=[f"{['🥇','🥈','🥉'][i] if i<3 else str(i+1)+'.'} {('@'+u.username) if u.username else u.first_name} — {balance:,} 🪙".replace(","," ") for i,(u,balance) in enumerate(rows)]
            await show_for_callback(callback, seasonal_message("🏝 Lavender Dream",f"Баланс: {user.wallet.balance:,} LDCoin\n\n🏆 Топ игроков\n"+("\n".join(lines) or "Пока нет игроков.")),reply_markup=menu(callback.from_user.id))
        elif section=="games":
            await show_for_callback(callback, seasonal_message("🎮 Игры","Выбери игру. У каждой игры отдельное ограничение на повторный запуск — один час."),reply_markup=back_keyboard(game_menu(user.telegram_id), user.telegram_id))
        elif section=="catalog":
            items=db.scalars(select(ShopItem).where(ShopItem.active.is_(True)).order_by(ShopItem.price.asc())).all()
            rows=[[InlineKeyboardButton(text=f"{item.name} · {item.price:,} 🪙".replace(","," "),callback_data="shop:"+item.item_key)] for item in items]
            await show_for_callback(callback, seasonal_message("🛍️ Каталог услуг","Покупки добавляются в инвентарь. Запросы на разбан и админку рассматривает владелец; монеты списываются только после одобрения."),reply_markup=back_keyboard(InlineKeyboardMarkup(inline_keyboard=rows), user.telegram_id))
        elif section=="eggs":
            await show_for_callback(callback, seasonal_message("🥚 Яйца питомцев","Выбери яйцо, чтобы получить питомца."),reply_markup=back_keyboard(egg_menu(user.telegram_id), user.telegram_id))
        elif section=="pets":
            pets=db.scalars(select(Pet).where(Pet.user_id==user.id)).all()
            rows=[[InlineKeyboardButton(text=("⏸ " if pet.active else "▶️ ")+pet.name,callback_data="pet:"+pet.id)] for pet in pets]
            await show_for_callback(callback, seasonal_message("🐾 Мои питомцы","\n".join(f"{pet.name} · {pet.rarity} · {pet.income_per_hour} LDCoin/ч" for pet in pets) or "Питомцев пока нет."),reply_markup=back_keyboard(InlineKeyboardMarkup(inline_keyboard=rows), user.telegram_id))
        elif section=="transfers":
            await show_for_callback(callback, "💸 Переводы\nФормат: /transfer TELEGRAM_ID СУММА\nЛимит одного перевода — 200 000 LDCoin.",reply_markup=menu(callback.from_user.id))
        elif section=="profile":
            rank=(db.scalar(select(func.count(User.id)).join(Wallet,Wallet.user_id==User.id).where(Wallet.balance>user.wallet.balance,User.status=="active")) or 0)+1
            games=db.scalar(select(func.count(UsageEvent.id)).where(UsageEvent.user_id==user.id,UsageEvent.event_type.like("game_%"))) or 0
            items=db.scalars(select(InventoryItem).where(InventoryItem.user_id==user.id)).all()
            pets=db.scalars(select(Pet).where(Pet.user_id==user.id)).all()
            body=f"@{user.username or user.first_name}\n🪙 Баланс: {user.wallet.balance:,} LDCoin\n🏆 Место в топе: #{rank}\n🎮 Игр сыграно: {games}\n🐾 Питомцев: {len(pets)}\n🎁 Покупки: "+(", ".join(f"{x.name} ×{x.quantity}" for x in items) or "пока нет")
            pet_rows=[[InlineKeyboardButton(text=("⏸ " if pet.active else "▶️ ")+pet.name,callback_data="pet:"+pet.id)] for pet in pets]
            keyboard=back_keyboard(InlineKeyboardMarkup(inline_keyboard=pet_rows), user.telegram_id)
            await show_for_callback(callback, seasonal_message("👤 Профиль",body.replace(","," ")),reply_markup=bind_keyboard(keyboard, callback.from_user.id))
        elif section=="jobs":
            state=db.get(WorkState,user.id)
            lines=[f"{key} — {job['name']}: {job['salary']:,} 🪙 / {job['cooldown']} ч" for key,job in JOBS.items() if not job.get("admin_only") or is_admin_id(user.telegram_id)]
            keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=job["name"],callback_data="job:"+key)] for key,job in JOBS.items() if not job.get("admin_only") or is_admin_id(user.telegram_id)]+[[InlineKeyboardButton(text="💼 Работать",callback_data="menu:work"),InlineKeyboardButton(text="Уволиться",callback_data="job:quit")]])
            active=f"Текущая профессия: {JOBS[state.job_key]['name']} · уровень {state.level}" if state and state.job_key in JOBS else "Профессия не выбрана."
            await show_for_callback(callback, seasonal_message("💼 Профессии",active+"\n\n"+ "\n".join(lines)),reply_markup=bind_keyboard(keyboard, callback.from_user.id))
        db.commit()


@dp.callback_query(F.data.startswith("game:"))
async def native_game(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    game=callback_payload(callback.data).split(":",1)[1]
    await callback.answer()
    if not callback.message: return
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        since=utcnow()-timedelta(hours=1)
        recent=db.scalar(select(func.count(UsageEvent.id)).where(UsageEvent.user_id==user.id,UsageEvent.event_type=="game_"+game,UsageEvent.created_at>=since)) or 0
        if recent:
            await show_for_callback(callback, "Эта игра снова станет доступна через час.",reply_markup=back_keyboard(game_menu(callback.from_user.id), callback.from_user.id))
            return
        if game in {"coin","guess"}:
            if game=="coin":
                keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Орёл",callback_data="gamechoice:coin:heads"),InlineKeyboardButton(text="Решка",callback_data="gamechoice:coin:tails")]])
                await show_for_callback(callback, "🪙 Выбери сторону монеты:",reply_markup=bind_keyboard(keyboard, callback.from_user.id))
            else:
                keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=str(n),callback_data=f"gamechoice:guess:{n}") for n in (1,2,3)],[InlineKeyboardButton(text=str(n),callback_data=f"gamechoice:guess:{n}") for n in (4,5,6)]])
                await show_for_callback(callback, "🃏 Угадай число от 1 до 6:",reply_markup=bind_keyboard(keyboard, callback.from_user.id))
            return
        roll=random.randint(1,6)
        if game=="slot":
            icons=["🍒","🍋","🍇","⭐"]; result=" ".join(random.choices(icons,k=3)); count=len(set(result.split())); reward=60 if count==1 else 25 if count==2 else 10
        elif game=="dice":
            result=f"🎲 Выпало: {roll}"; reward=10+roll*5
        elif game=="coin":
            result=""; reward=0
        elif game=="darts":
            score=random.randint(1,10); result=f"🎯 Попадание: {score}/10"; reward=score*5
        elif game=="guess":
            result=f"Загаданное число: {roll}"; reward=0
        else:
            await show_for_callback(callback, "Игра не найдена."); return
        credit(db,user,reward,"Награда за игру: "+game,"game_reward")
        log_event(db,user.id,"game_"+game,"telegram")
        db.commit()
        await show_for_callback(callback, seasonal_message("🎮 Результат игры",f"{result}\nНачислено: {reward} LDCoin\nБаланс: {user.wallet.balance:,} LDCoin".replace(","," ")),reply_markup=game_menu(callback.from_user.id))


@dp.callback_query(F.data.startswith("gamechoice:"))
async def native_game_choice(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    _,game,choice=callback_payload(callback.data).split(":")
    await callback.answer()
    if not callback.message: return
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        since=utcnow()-timedelta(hours=1)
        recent=db.scalar(select(func.count(UsageEvent.id)).where(UsageEvent.user_id==user.id,UsageEvent.event_type=="game_"+game,UsageEvent.created_at>=since)) or 0
        if recent:
            await show_for_callback(callback, "Эта игра снова станет доступна через час."); return
        if game=="coin":
            landed=random.choice(["heads","tails"])
            reward=40 if choice==landed else 0
            result=("Орёл" if landed=="heads" else "Решка")+(" — угадал!" if reward else " — не угадал.")
        elif game=="guess":
            landed=random.randint(1,6); guess=int(choice)
            reward=100 if guess==landed else 0
            result=f"Загаданное число: {landed}. Твой выбор: {guess}."
        else: return
        if reward: credit(db,user,reward,"Награда за игру: "+game,"game_reward")
        log_event(db,user.id,"game_"+game,"telegram")
        db.commit()
        await show_for_callback(callback, seasonal_message("🎮 Результат игры",f"{result}\nНачислено: {reward} LDCoin\nБаланс: {user.wallet.balance:,} LDCoin".replace(","," ")),reply_markup=game_menu(callback.from_user.id))


@dp.callback_query(F.data.startswith("egg:"))
async def native_egg_buy(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    key=callback_payload(callback.data).split(":",1)[1]
    eggs={
      "ordinary":("🥚 Обычное яйцо",1000,[("🐹 Хомячок",70,"ordinary"),("🐰 Кролик",15,"uncommon"),("🐱 Котёнок",7,"rare"),("🦊 Лисёнок",6,"epic"),("🦄 Маленький единорог",2,"legendary")]),
      "ocean":("🌊 Морское яйцо",30000,[("🐠 Рыбка",70,"ordinary"),("🐙 Осьминожек",15,"uncommon"),("🦀 Крабик",7,"rare"),("🐬 Дельфинёнок",6,"epic"),("🧜‍♀️ Морской котёнок",2,"legendary")]),
      "tropical":("🌴 Тропическое яйцо",60000,[("🦜 Попугайчик",70,"ordinary"),("🦎 Ящерка",15,"uncommon"),("🐒 Обезьянка",7,"rare"),("🦩 Фламинго",6,"epic"),("🐆 Радужный леопард",2,"legendary")]),
      "mystic":("🌙 Мистическое яйцо",150000,[("🐈 Лунный кот",70,"ordinary"),("🦋 Ночная бабочка",15,"uncommon"),("🐺 Серебряный волк",7,"rare"),("🦌 Лунный олень",6,"epic"),("🐉 Дракон бездны",2,"legendary")]),
      "legendary":("💎 Легендарное яйцо",500000,[("🦊 Кристальный лис",70,"ordinary"),("🐺 Звёздный волк",15,"uncommon"),("🦄 Радужный единорог",7,"rare"),("🐉 Небесный дракон",6,"epic"),("🌌 Космический феникс",2,"legendary")]),
      "divine":("👑 Божественное яйцо",1000000,[("🐈‍⬛ Тёмная луна",70,"ordinary"),("🦋 Звёздная бабочка",15,"uncommon"),("🦌 Небесный олень",7,"rare"),("🐉 Императорский дракон",6,"epic"),("❔ Неизвестный питомец",2,"legendary")]),
      "cursed":("🥚 Проклятое яйцо",10000,[("🐈‍⬛ Кот без глаз",70,"ordinary"),("🦇 Кровавая летучая мышь",15,"uncommon"),("🕷️ Чёрная вдова",7,"rare"),("🐺 Оборотень",2,"legendary")]),
    }
    await callback.answer()
    if key not in eggs or not callback.message: return
    name,price,pets=eggs[key]
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        if user.wallet.balance<price:
            await show_for_callback(callback, "Недостаточно LDCoin для покупки.")
            return
        try:
            pet_name,_,rarity=random.choices(pets,weights=[p[1] for p in pets],k=1)[0]
            system=ensure_system_wallet(db)
            post_transaction(db,"egg_purchase",[(user.wallet,-price),(system,price)],user.id,"Покупка: "+name)
            pet_income = PET_INCOME_BY_RARITY[rarity]
            db.add(Pet(user_id=user.id,name=pet_name,rarity=rarity,income_per_hour=pet_income,active=False))
            log_event(db,user.id,"egg_open","telegram")
            db.commit()
            await show_for_callback(callback, seasonal_message("🥚 Яйцо открыто!",f"Из {name} появился питомец: {pet_name}!\nРедкость: {PET_RARITY_LABELS.get(rarity, rarity)}\nДоход: {pet_income:,} LDCoin/час\nПитомец пока неактивен — включи его в разделе «Питомцы».\nСписано: {price:,} LDCoin".replace(","," ")),reply_markup=menu(callback.from_user.id))
        except Exception as exc:
            db.rollback()
            await show_for_callback(callback, "Не удалось открыть яйцо: "+str(exc))


@dp.callback_query(F.data.startswith("shop:"))
async def native_shop_buy(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    key=callback_payload(callback.data).split(":",1)[1]
    await callback.answer()
    if not callback.message:return
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        item=db.scalar(select(ShopItem).where(ShopItem.item_key==key,ShopItem.active.is_(True)))
        if not item:
            await show_for_callback(callback, "Товар больше не доступен.");return
        if user.wallet.balance<item.price:
            await show_for_callback(callback, "Недостаточно LDCoin.");return
        if item.category=="service_request":
            pending=db.scalar(select(CatalogRequest).where(
                CatalogRequest.user_id==user.id,
                CatalogRequest.item_key==item.item_key,
                CatalogRequest.status=="pending",
            ))
            if pending:
                await show_for_callback(callback, "У тебя уже есть ожидающий рассмотрения запрос на эту услугу.")
                return
            request=CatalogRequest(user_id=user.id,item_key=item.item_key,item_name=item.name,price=item.price,status="pending")
            db.add(request)
            owner=db.scalar(select(User).where(User.telegram_id==settings.owner_id)) if settings.owner_id else None
            if owner:
                db.add(Notification(user_id=owner.id,category="catalog_request",title="Новый запрос в каталоге",
                    body=f"{user.first_name or user.username or user.telegram_id}: {item.name} — {item.price:,} LDCoin. Открой админ-панель для решения."))
            db.add(Notification(user_id=user.id,category="catalog_request",title="Запрос отправлен владельцу",
                body=f"Запрос «{item.name}» ожидает решения владельца. Монеты пока не списаны."))
            log_event(db,user.id,"catalog_request","telegram")
            db.commit()
            try:
                if settings.owner_id:
                    await callback.bot.send_message(settings.owner_id,
                        f"📨 Новый запрос LDCoin: {item.name}\nПользователь: {user.first_name or user.username or user.telegram_id}\nЦена: {item.price:,} LDCoin\nЗапрос можно рассмотреть в админ-панели Mini App.")
            except Exception:
                logger.exception("Не удалось уведомить владельца о запросе каталога")
            await show_for_callback(callback, "Запрос отправлен владельцу. Монеты спишутся только после одобрения.",reply_markup=menu(callback.from_user.id))
            return
        system=ensure_system_wallet(db)
        post_transaction(db,"shop_purchase",[(user.wallet,-item.price),(system,item.price)],user.id,"Покупка: "+item.name)
        inventory=db.scalar(select(InventoryItem).where(InventoryItem.user_id==user.id,InventoryItem.item_key==key))
        if inventory: inventory.quantity+=1
        else: db.add(InventoryItem(user_id=user.id,item_key=key,name=item.name,quantity=1))
        log_event(db,user.id,"shop_purchase","telegram")
        db.add(Notification(user_id=user.id,category="purchase",title="Покупка оформлена",
            body=f"«{item.name}» добавлено в инвентарь. Для применения услуги обратись к администрации сообщества."))
        db.commit()
        await show_for_callback(callback, f"Куплено: {item.name}. Остаток: {user.wallet.balance:,} LDCoin".replace(","," "),reply_markup=menu(callback.from_user.id))


@dp.callback_query(F.data.startswith("pet:"))
async def native_pet_toggle(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    pet_id=callback_payload(callback.data).split(":",1)[1]
    await callback.answer()
    if not callback.message:return
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        pet=db.scalar(select(Pet).where(Pet.id==pet_id,Pet.user_id==user.id))
        if not pet:
            await show_for_callback(callback, "Питомец не найден.");return
        income = normalize_pet_income(pet)
        pet.active=not pet.active
        pet.last_collected_at = utcnow() if pet.active else None
        db.commit()
        state = "активирован" if pet.active else "отключён"
        status = "Доход начисляется, пока питомец активен." if pet.active else "Доход сейчас не начисляется."
        await show_for_callback(
            callback,
            f"Питомец {state}: {pet.name}\nРедкость: {PET_RARITY_LABELS.get(pet.rarity, pet.rarity)}\nДоход: {income:,} LDCoin/час\n{status}".replace(",", " "),
            reply_markup=menu(callback.from_user.id),
        )


@dp.callback_query(F.data.startswith("job:"))
async def native_job(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    key=callback_payload(callback.data).split(":",1)[1]
    await callback.answer()
    if not callback.message: return
    with SessionLocal() as db:
        user=load_callback_user(callback,db)
        state=db.get(WorkState,user.id)
        if key=="quit":
            if not state or not state.job_key:
                await show_for_callback(callback, "У тебя нет активной профессии."); return
            state.job_key=None; state.streak=0; state.switch_available_at=utcnow()+timedelta(hours=12)
            db.commit()
            await show_for_callback(callback, "Ты уволился. Сменить профессию можно через 12 часов.",reply_markup=menu(callback.from_user.id))
            return
        if key not in JOBS or (JOBS[key].get("admin_only") and not is_admin_id(user.telegram_id)):
            await show_for_callback(callback, "Эта профессия недоступна."); return
        if state and state.switch_available_at and state.switch_available_at>utcnow():
            await show_for_callback(callback, "Смена профессии пока недоступна."); return
        if state and state.job_key and state.job_key!=key:
            await show_for_callback(callback, "Сначала уволься с текущей работы."); return
        if not state:
            state=WorkState(user_id=user.id); db.add(state)
        if not state.job_key:
            if user.wallet.balance<1000:
                await show_for_callback(callback, "Для устройства нужно 1 000 LDCoin."); return
            system=ensure_system_wallet(db)
            post_transaction(db,"job_entry",[(user.wallet,-1000),(system,1000)],user.id,"Устройство на работу")
        state.job_key=key
        db.commit()
        await show_for_callback(callback, "Профессия выбрана: "+JOBS[key]["name"],reply_markup=menu(callback.from_user.id))



@dp.callback_query(F.data.startswith("admin:home"))
async def admin_menu_callback(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    await callback.answer()
    if not callback.from_user or not is_admin_id(callback.from_user.id):
        if callback.message:
            await show_for_callback(callback, "Недостаточно прав.")
        return
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Выдать", callback_data="admin:give"), InlineKeyboardButton(text="➖ Снять", callback_data="admin:take")],
        [InlineKeyboardButton(text="🔄 Установить баланс", callback_data="admin:set"), InlineKeyboardButton(text="🔎 Баланс", callback_data="admin:user")],
        [InlineKeyboardButton(text="🛍️ Каталог", callback_data="admin:catalog")],
        [InlineKeyboardButton(text="👥 Пользователи", callback_data="admin:users"), InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats")],
        [InlineKeyboardButton(text="🚫 Блокировка", callback_data="admin:ban")],
        [InlineKeyboardButton(text="⬅️ Вернуться назад", callback_data="nav:home")],
        [InlineKeyboardButton(text="⚙️ Главное меню админ-панели", callback_data="admin:home")],
    ])
    await show_for_callback(callback, seasonal_message("⚙️ Админ-панель", "Выбери действие для управления LDCoin."), reply_markup=back_keyboard(keyboard, callback.from_user.id))


@dp.callback_query(F.data.startswith("admin:"))
async def admin_action_callback(callback: CallbackQuery):
    if not await callback_owner_check(callback):
        return
    action = callback_payload(callback.data).split(":", 1)[1]
    await callback.answer()
    if not callback.from_user or not is_admin_id(callback.from_user.id):
        if callback.message:
            await show_for_callback(callback, "Недостаточно прав.")
        return
    instructions = {
        "give": "Выдать монеты: /give TELEGRAM_ID СУММА",
        "take": "Снять монеты: /take TELEGRAM_ID СУММА",
        "set": "Установить баланс: /setbalance TELEGRAM_ID СУММА",
        "user": "Посмотреть баланс: /user TELEGRAM_ID",
        "catalog": "Товары: /item_add key|Название|категория|цена; /item_edit key|Название|категория|цена; /item_del key",
        "users": "Список пользователей: /users",
        "stats": "Статистика: /stats",
        "ban": "Блокировка: /ban TELEGRAM_ID или /unban TELEGRAM_ID",
    }
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад в админ-панель", callback_data="admin:home")],
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home")],
    ])
    await show_for_callback(callback, seasonal_message("⚙️ Управление", instructions.get(action, "Выбери действие в админ-панели.")), reply_markup=back_keyboard(keyboard, callback.from_user.id))

@dp.message(Command("transfer"))
async def transfer_command(message: Message):
    parts = (message.text or "").split()
    recipient_id = None
    recipient_ref = None
    if message.reply_to_message and message.reply_to_message.from_user and len(parts) == 2 and parts[1].isdigit():
        recipient_id = message.reply_to_message.from_user.id
        amount = int(parts[1])
    elif len(parts) == 3 and parts[2].isdigit():
        recipient_ref = parts[1].lstrip("@")
        amount = int(parts[2])
        if recipient_ref.isdigit():
            recipient_id = int(recipient_ref)
    else:
        await show_for_message(message, "Формат: /transfer TELEGRAM_ID СУММА или ответь на сообщение пользователя командой /transfer СУММА.")
        return
    with SessionLocal() as db:
        sender = load_user(message, db)
        recipient = db.scalar(select(User).where(User.telegram_id == recipient_id)) if recipient_id else db.scalar(select(User).where(func.lower(User.username) == recipient_ref.lower()))
        if recipient is None:
            await show_for_message(message, "Получатель ещё не зарегистрирован в LDCoin. Пусть он отправит /start боту.")
            return
        try:
            transfer(db, sender, recipient, amount)
            db.commit()
            body = f"Отправлено: {amount:,} LDCoin.\nТекущий баланс: {sender.wallet.balance:,} LDCoin.".replace(",", " ")
            await show_for_message(message, seasonal_message("💸 Перевод выполнен", body), reply_markup=menu(message.from_user.id if message.from_user else None))
        except ValueError as exc:
            db.rollback()
            await show_for_message(message, seasonal_message("Перевод не выполнен", str(exc)), reply_markup=menu(message.from_user.id if message.from_user else None))


@dp.message(Command("top"))
@dp.message(F.text.casefold() == "топ")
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
        await show_for_message(message, seasonal_message("🏆 Топ игроков", "\n".join(lines) or "Пока нет игроков."), reply_markup=menu(message.from_user.id if message.from_user else None))


@dp.message(Command("games"))
@dp.message(F.text.casefold() == "игры")
async def games_command(message: Message):
    await show_for_message(message, seasonal_message("🎮 Игры LDCoin", "Выбери игру. Каждая игра доступна раз в час."), reply_markup=game_menu(message.from_user.id if message.from_user else None))


@dp.message(Command("catalog"))
@dp.message(F.text.casefold() == "каталог")
async def catalog_command(message: Message):
    await show_for_message(message, seasonal_message("📦 Каталог LDCoin", "Выбери яйцо, чтобы купить и открыть его прямо здесь."), reply_markup=back_keyboard(egg_menu(), message.from_user.id if message.from_user else None))



@dp.message(Command("admin"), F.chat.type == "private")
async def admin_panel(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Эта панель доступна только владельцу и администраторам.")
        return
    await show_for_message(message, seasonal_message("⚙ Админ-панель", "Выбери нужный инструмент в панели управления."), reply_markup=bind_keyboard(InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⚙️ Открыть админ-панель", callback_data="admin:home")],[InlineKeyboardButton(text="⬅️ Главное меню", callback_data="nav:home")]]), message.from_user.id if message.from_user else 0))


@dp.message(Command("give"), F.chat.type == "private")
@dp.message(Command("take"), F.chat.type == "private")
@dp.message(Command("setbalance"), F.chat.type == "private")
async def admin_balance_command(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Недостаточно прав.")
        return
    parts=(message.text or "").split()
    if len(parts)!=3 or not parts[1].isdigit() or not parts[2].isdigit():
        await show_for_message(message, "Формат: /give ID сумма, /take ID сумма или /setbalance ID сумма")
        return
    target_id,amount=int(parts[1]),int(parts[2])
    if amount>1_000_000_000:
        await show_for_message(message, "Слишком большая сумма."); return
    with SessionLocal() as db:
        target=db.scalar(select(User).where(User.telegram_id==target_id))
        if not target:
            await show_for_message(message, "Пользователь не найден."); return
        try:
            if parts[0].startswith("/give"):
                credit(db,target,amount,"Выдано администратором","admin_credit")
            elif parts[0].startswith("/take"):
                system=ensure_system_wallet(db)
                post_transaction(db,"admin_debit",[(target.wallet,-amount),(system,amount)],message.from_user.id,"Снято администратором")
            else:
                delta=amount-target.wallet.balance
                if delta>0: credit(db,target,delta,"Установка баланса администратором","admin_balance")
                elif delta<0:
                    system=ensure_system_wallet(db)
                    post_transaction(db,"admin_balance",[(target.wallet,delta),(system,-delta)],message.from_user.id,"Установка баланса администратором")
            db.commit()
            await show_for_message(message, f"Баланс обновлён: {target.wallet.balance:,} LDCoin".replace(","," "))
        except ValueError as exc:
            db.rollback(); await show_for_message(message, str(exc))


@dp.message(Command("user"), F.chat.type == "private")
async def admin_user_command(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Недостаточно прав."); return
    parts=(message.text or "").split()
    if len(parts)!=2 or not parts[1].isdigit():
        await show_for_message(message, "Формат: /user TELEGRAM_ID"); return
    with SessionLocal() as db:
        target=db.scalar(select(User).where(User.telegram_id==int(parts[1])))
        if not target:
            await show_for_message(message, "Пользователь не найден."); return
        await show_for_message(message, f"ID: {target.telegram_id}\nUsername: @{target.username or '—'}\nБаланс: {target.wallet.balance:,} LDCoin\nСтатус: {target.status}".replace(","," "))


@dp.message(Command("ban"), F.chat.type == "private")
@dp.message(Command("unban"), F.chat.type == "private")
async def admin_user_status(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Недостаточно прав."); return
    parts=(message.text or "").split()
    if len(parts)!=2 or not parts[1].isdigit():
        await show_for_message(message, "Формат: /ban ID или /unban ID"); return
    with SessionLocal() as db:
        target=db.scalar(select(User).where(User.telegram_id==int(parts[1])))
        if not target:
            await show_for_message(message, "Пользователь не найден."); return
        target.status="banned" if parts[0].startswith("/ban") else "active"
        db.commit()
        await show_for_message(message, "Статус обновлён: "+target.status)


@dp.message(Command("item_add"), F.chat.type == "private")
@dp.message(Command("item_edit"), F.chat.type == "private")
async def admin_item_save(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Недостаточно прав."); return
    parts=(message.text or "").partition(" ")[2].split("|")
    if len(parts)!=4:
        await show_for_message(message, "Формат: /item_add key|Название|категория|цена (или /item_edit ...)"); return
    key,name,category,raw_price=[x.strip() for x in parts]
    if not raw_price.isdigit():
        await show_for_message(message, "Цена должна быть целым числом."); return
    with SessionLocal() as db:
        item=db.scalar(select(ShopItem).where(ShopItem.item_key==key))
        if message.text.startswith("/item_add") and item:
            await show_for_message(message, "Такой ключ уже существует."); return
        if message.text.startswith("/item_edit") and not item:
            await show_for_message(message, "Товар не найден."); return
        if not item:
            item=ShopItem(item_key=key,name=name,category=category,price=int(raw_price),active=True);db.add(item)
        else:
            item.name=name;item.category=category;item.price=int(raw_price);item.active=True
        db.commit()
        await show_for_message(message, "Товар сохранён: "+name)


@dp.message(Command("item_del"), F.chat.type == "private")
async def admin_item_delete(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Недостаточно прав."); return
    key=(message.text or "").partition(" ")[2].strip()
    if not key:
        await show_for_message(message, "Формат: /item_del key"); return
    with SessionLocal() as db:
        item=db.scalar(select(ShopItem).where(ShopItem.item_key==key))
        if not item:
            await show_for_message(message, "Товар не найден."); return
        item.active=False
        db.commit()
        await show_for_message(message, "Товар удалён из каталога.")


@dp.message(Command("users"), F.chat.type == "private")
async def admin_users_list(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        await show_for_message(message, "Недостаточно прав."); return
    with SessionLocal() as db:
        users=db.scalars(select(User).order_by(User.created_at.desc()).limit(30)).all()
        lines=[f"{u.first_name} (@{u.username or '—'}) · ID {u.telegram_id} · {u.wallet.balance:,} 🪙 · {u.status}".replace(","," ") for u in users]
        await show_for_message(message, "👥 Последние пользователи:\n"+("\n".join(lines) or "Пока нет пользователей."))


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
        await show_for_message(message, seasonal_message("📊 LDCoin — статистика", body), reply_markup=menu(message.from_user.id if message.from_user else None))


@dp.message(F.chat.type == "private")
async def unknown_message(message: Message):
    print("LDCoin diagnostic: private fallback handler entered", flush=True)
    logger.info("Private fallback handler entered: text_message=%s", bool(message.text))
    if message.text and message.text.startswith("/"):
        body = "Неизвестная команда. Напиши /help, чтобы увидеть список команд."
    elif message.text:
        body = "Пока не распознал сообщение. Используй кнопки под сообщением или /help."
    else:
        return
    await show_for_message(message, seasonal_message("Неизвестное действие", body), reply_markup=menu(message.from_user.id if message.from_user else None))


@dp.errors()
async def log_dispatcher_error(event: ErrorEvent):
    logger.error(
        "Unhandled aiogram update error",
        exc_info=(type(event.exception), event.exception, event.exception.__traceback__),
    )
    message = event.update.message if event.update else None
    if message and message.chat.type == "private":
        try:
            await show_for_message(message, 
                seasonal_message("Произошла ошибка", "Попробуй ещё раз чуть позже."),
                reply_markup=menu(message.from_user.id if message.from_user else None),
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
    # Keep Telegram's global menu button pointed at this deployment's current Mini App.
    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="LDCoin",
                web_app=WebAppInfo(url=public_app_url()),
            )
        )
        logger.info("Telegram Mini App menu button configured: %s", public_app_url())
    except Exception:
        # A menu-button configuration problem must not take the bot offline.
        logger.exception("Could not update Telegram Mini App menu button")

    info = await bot.get_webhook_info()
    logger.info("Telegram bot authorized: @%s (id=%s)", identity.username, identity.id)
    logger.info("Telegram webhook active: %s; pending updates: %s", info.url, info.pending_update_count)
    if info.last_error_message:
        logger.warning("Telegram reports last webhook error: %s", info.last_error_message)
