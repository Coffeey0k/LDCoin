"""Run migrations and the Telegram webhook/API in one Render Web Service."""
import logging
import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config


def migrate_database():
    backend_dir = Path(__file__).resolve().parent
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "migrations"))
    command.upgrade(config, "head")


def main():
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.info("Applying PostgreSQL migrations before starting LDCoin...")
    migrate_database()
    logging.info("Database migrations completed successfully.")
    logging.info("Starting one Render Web Service: FastAPI + Telegram webhook.")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
