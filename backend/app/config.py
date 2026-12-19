import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def reload_env() -> None:
    """(Re)load backend/.env, so a key added while the backend runs is picked up."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=True)


reload_env()


# SQLite for local development; set DATABASE_URL to a PostgreSQL URL in production,
# e.g. postgresql+psycopg://user:pass@localhost:5432/sa_tracker
DATABASE_URL = os.getenv("DATABASE_URL") or "sqlite:///./sa_tracker.db"
# Hosted Postgres (e.g. Neon) hands out postgres:// or postgresql:// URLs; use the psycopg 3 driver
for _prefix in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_prefix):]
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
# Run AI categorisation automatically after each upload (when an API key is set)
AI_ON_IMPORT = os.getenv("SA_AI_ON_IMPORT", "1") != "0"
