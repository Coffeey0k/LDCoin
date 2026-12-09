from app.bot import SEASONS, season_for_month, seasonal_message


def test_season_mapping_covers_all_calendar_months():
    assert [season_for_month(month)["label"] for month in range(1, 13)] == [
        "ЗИМНИЙ СЕЗОН",
        "ЗИМНИЙ СЕЗОН",
        "ВЕСЕННИЙ СЕЗОН",
        "ВЕСЕННИЙ СЕЗОН",
        "ВЕСЕННИЙ СЕЗОН",
        "ЛЕТНИЙ СЕЗОН",
        "ЛЕТНИЙ СЕЗОН",
        "ЛЕТНИЙ СЕЗОН",
        "ОСЕННИЙ СЕЗОН",
        "ОСЕННИЙ СЕЗОН",
        "ОСЕННИЙ СЕЗОН",
        "ЗИМНИЙ СЕЗОН",
    ]


def test_seasonal_message_uses_distinct_decoration():
    winter = seasonal_message("Проверка", "Сообщение", month=1)
    spring = seasonal_message("Проверка", "Сообщение", month=4)
    summer = seasonal_message("Проверка", "Сообщение", month=7)
    autumn = seasonal_message("Проверка", "Сообщение", month=10)

    assert all(season["ornament"] in winter for season in [SEASONS["winter"]])
    assert SEASONS["spring"]["ornament"] in spring
    assert SEASONS["summer"]["ornament"] in summer
    assert SEASONS["autumn"]["ornament"] in autumn
    assert len({winter, spring, summer, autumn}) == 4
