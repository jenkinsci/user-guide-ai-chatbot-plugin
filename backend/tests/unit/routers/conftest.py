import os

# The routers create the database engine on import, nothing connects to it
os.environ.setdefault("POSTGRES_URL", "postgresql+asyncpg://user:pass@localhost/test")
