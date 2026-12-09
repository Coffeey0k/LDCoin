import pytest
from pydantic import ValidationError

from app.api import ThemeBody


@pytest.mark.parametrize(
    "theme",
    [
        "lavender", "light", "dark", "neon", "autumn", "azure", "sand",
        "white", "green", "hell", "orange", "paper", "glass", "pixel",
        "terminal", "ice", "graphite", "rgb", "ocean",
    ],
)
def test_supported_themes_are_accepted(theme):
    assert ThemeBody(theme=theme).theme == theme


def test_unknown_theme_is_rejected():
    with pytest.raises(ValidationError):
        ThemeBody(theme="not-a-theme")
