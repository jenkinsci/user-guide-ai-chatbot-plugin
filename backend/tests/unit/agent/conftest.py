# CI has no .env, so give the agent modules the settings and vector DB they load on import
import os
import sys
import types

for key, value in {
    "POSTGRES_URL": "postgresql+asyncpg://user:pass@localhost/db",
    "ROUTER_LLM_TEMPERATURE": "0",
    "ROUTER_LLM_MAX_TOKENS": "0",
    "FINAL_LLM_TEMPERATURE": "0",
    "FINAL_LLM_MAX_TOKENS": "0",
}.items():
    os.environ.setdefault(key, value)

demo_qdrant = types.ModuleType("vectordb.qdrant")
demo_qdrant.get_vector_store = None
demo_qdrant.get_with_metadata = None
demo_qdrant.get_embedding_tokenizer = None
sys.modules.setdefault("vectordb.qdrant", demo_qdrant)
