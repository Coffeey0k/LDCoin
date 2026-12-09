import asyncio

from aiogram.types import CallbackQuery, User

from app.bot import (
    SEASONS,
    callback_owner_check,
    callback_payload,
    public_app_url,
    season_for_month,
    seasonal_message,
    MINI_APP_BUILD,
)
from app.config import settings



def test_season_mapping_covers_all_calendar_months():
    assert [season_for_month(month) for month in range(1, 13)] == [
        SEASONS["winter"], SEASONS["winter"],
        SEASONS["spring"], SEASONS["spring"], SEASONS["spring"],
        SEASONS["summer"], SEASONS["summer"], SEASONS["summer"],
        SEASONS["autumn"], SEASONS["autumn"], SEASONS["autumn"],
        SEASONS["winter"],
    ]


def test_seasonal_message_uses_distinct_decoration_without_season_labels():
    messages = [seasonal_message("Проверка", "Сообщение", month) for month in (1, 4, 7, 10)]
    assert len(set(messages)) == 4
    assert all("СЕЗОН" not in message.upper() for message in messages)
    for month, key in ((1, "winter"), (4, "spring"), (7, "summer"), (10, "autumn")):
        assert SEASONS[key]["ornament"] in seasonal_message("Проверка", "Сообщение", month)

def test_callback_payload_removes_user_binding_suffix():
    assert callback_payload("admin:home|u123456") == "admin:home"
    assert callback_payload("gamechoice:coin:heads|u42") == "gamechoice:coin:heads"


def test_callback_payload_handles_empty_and_unbound_data():
    assert callback_payload(None) == ""
    assert callback_payload("nav:home") == "nav:home"


def test_callback_owner_check_keeps_frozen_callback_query_unchanged():
    callback = CallbackQuery(
        id="callback-test",
        from_user=User(id=123456, is_bot=False, first_name="Tester"),
        chat_instance="chat-test",
        data="admin:home|u123456",
    )

    assert asyncio.run(callback_owner_check(callback)) is True
    assert callback.data == "admin:home|u123456"
    assert callback_payload(callback.data) == "admin:home"



def test_public_app_url_uses_current_render_service_when_webapp_url_is_stale(monkeypatch):
    monkeypatch.setattr(settings, "webapp_url", "https://old-service.onrender.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://current-service.onrender.com")

    assert public_app_url() == (
        f"https://current-service.onrender.com/app/?v={MINI_APP_BUILD}"
    )


def test_public_app_url_preserves_a_custom_https_domain(monkeypatch):
    monkeypatch.setattr(settings, "webapp_url", "https://coins.example.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://service.onrender.com")

    assert public_app_url() == f"https://coins.example.com/app/?v={MINI_APP_BUILD}"
