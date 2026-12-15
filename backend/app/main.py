import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot
from aiogram.types import Update
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import models  # noqa: F401 - register all ORM models for Alembic
from .api import router
from .economy_api import router as economy_router
from .bot import dp, configure_webhook, webhook_secret
from .config import settings
from .db import engine

logger = logging.getLogger(__name__)
bot = Bot(settings.bot_token) if settings.bot_token else None
CONTAINER_ROOT = Path("/app")
PROJECT_DIR = CONTAINER_ROOT if (CONTAINER_ROOT / "miniapp").exists() else Path(__file__).resolve().parents[2]
web_dir = PROJECT_DIR / "miniapp"
dashboard_file = PROJECT_DIR / "dashboard" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if bot is None:
        raise RuntimeError("BOT_TOKEN не задан в Render Environment")
    # Schema changes are applied once by backend/start.py before Uvicorn starts.
    # Do not use create_all here: it cannot repair columns in an existing Supabase DB.
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    await configure_webhook(bot)
    app.state.telegram_bot = bot
    logger.info("LDCoin service is ready; Telegram webhook is active.")
    try:
        yield
    finally:
        try:
            await bot.session.close()
        except Exception:
            logger.exception("Error while closing Telegram bot session")


app = FastAPI(title="LDCoin 2.0 API", version="2.1.0", lifespan=lifespan)
app.include_router(router)
app.include_router(economy_router)


@app.get("/health")
@app.head("/health")
@app.get("/healthz")
@app.head("/healthz")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "service": "ldcoin", "database": "ok"}
    except Exception:
        logger.exception("Health check: database connection failed")
        return JSONResponse(status_code=503, content={"status": "error", "database": "unavailable"})


@app.post("/telegram/webhook")
async def telegram_webhook(
    request: Request,
    secret_header: str = Header(default="", alias="X-Telegram-Bot-Api-Secret-Token"),
):
    print("LDCoin diagnostic: webhook route entered", flush=True)
    if bot is None:
        raise HTTPException(status_code=503, detail="Telegram bot is not configured")
    if not hmac.compare_digest(secret_header, webhook_secret()):
        raise HTTPException(status_code=403, detail="Invalid Telegram webhook secret")
    try:
        payload = await request.json()
        telegram_bot = request.app.state.telegram_bot
        update = Update.model_validate(payload, context={"bot": telegram_bot})
        update_type = next(
            (key for key in (
                "message", "edited_message", "channel_post", "edited_channel_post",
                "business_message", "edited_business_message", "callback_query",
                "inline_query", "chosen_inline_result", "my_chat_member",
                "chat_member", "chat_join_request", "poll", "poll_answer",
            ) if key in payload),
            "unknown",
        )
        incoming_message = update.message or update.edited_message
        chat_type = incoming_message.chat.type if incoming_message else "n/a"
        print(f"LDCoin diagnostic: update received id={update.update_id} type={update_type} chat_type={chat_type}", flush=True)
        await dp.feed_update(telegram_bot, update)
        print(f"LDCoin diagnostic: update dispatch completed id={update.update_id}", flush=True)
    except Exception:
        logger.exception("Failed to process incoming Telegram update")
        # Return 500 for transient failures so Telegram can retry the update.
        return JSONResponse(status_code=500, content={"ok": False, "description": "update processing failed"})
    return {"ok": True}


if web_dir.exists():
    app.mount("/assets", StaticFiles(directory=web_dir), name="assets")


@app.get("/app", include_in_schema=False)
@app.get("/app/", include_in_schema=False)
def mini_app():
    page = web_dir / "index.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="Mini App files are missing")
    return FileResponse(page, headers={"Cache-Control": "no-store"})


@app.get("/", include_in_schema=False)
def dashboard():
    if dashboard_file.exists():
        return FileResponse(dashboard_file, headers={"Cache-Control": "no-store"})
    return {"service": "LDCoin 2.0", "app": "/app", "health": "/health", "docs": "/docs"}
