from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


def normalize_database_url(value: str) -> str:
    """Normalize Render/Supabase PostgreSQL URLs for the psycopg 3 driver."""
    url = make_url(value)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername == "postgresql+psycopg" and url.host not in {"localhost", "127.0.0.1", "db"}:
        query = dict(url.query)
        query.setdefault("sslmode", "require")
        url = url.set(query=query)
    return url.render_as_string(hide_password=False)


class Settings(BaseSettings):
    bot_token: str = ""
    owner_id: int = 0
    admin_ids: str = ""
    database_url: str = "postgresql+psycopg://ldcoin:change-me@localhost:5432/ldcoin"
    webapp_url: str = "http://localhost:8000"
    telegram_init_data_max_age: int = 86400
    app_env: str = "development"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    @property
    def admin_id_set(self) -> set[int]:
        ids = set()
        for value in self.admin_ids.split(","):
            value = value.strip()
            if value.isdigit():
                ids.add(int(value))
        return ids

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_database_url(self.database_url)


settings = Settings()
