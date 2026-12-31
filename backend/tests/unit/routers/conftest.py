# CI has no .env, so provide the database URL loaded by database.py on import.
import os

os.environ.setdefault("POSTGRES_URL", "postgresql+asyncpg://user:pass@localhost/db")
