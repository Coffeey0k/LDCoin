from app.bot import SEASONS, season_for_month, seasonal_message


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
