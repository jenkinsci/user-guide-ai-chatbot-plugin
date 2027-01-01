import importlib
import sys
from unittest.mock import MagicMock


def test_qdrant_lazy_import_and_synchronized_token_rotation(monkeypatch):
    for k in (
        "QDRANT_HOST",
        "QDRANT_PORT",
        "EMBEDDING_SIZE",
        "HUGGING_FACE_EMBEDDING_NAME",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("QDRANT_SECRET_KEY", "test-secret")
    prev = sys.modules.pop("vectordb.qdrant", None)
    try:
        dense, sparse = MagicMock(), MagicMock()
        monkeypatch.setattr("dotenv.load_dotenv", lambda: None)
        monkeypatch.setattr("langchain_huggingface.HuggingFaceEmbeddings", dense)
        monkeypatch.setattr("langchain_qdrant.FastEmbedSparse", sparse)
        mod = importlib.import_module("vectordb.qdrant")
        assert not dense.called and not sparse.called

        now = [100.0]
        monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])
        monkeypatch.setattr(
            mod, "QdrantClient", lambda **kw: MagicMock(api_key=kw["api_key"])
        )
        monkeypatch.setattr(mod, "QdrantVectorStore", lambda **kw: MagicMock(**kw))
        monkeypatch.setattr(mod, "_get_embeddings", lambda: (MagicMock(), MagicMock()))
        monkeypatch.setattr(
            mod, "generate_admin_token", MagicMock(side_effect=["t1", "t2"])
        )
        mod.get_qdrant_client.cache_clear()
        mod._build_vector_store.cache_clear()

        s1 = mod.get_vector_store()
        assert mod.get_vector_store() is s1 and s1.client.api_key == "t1"
        now[0] += 3300.0
        s2 = mod.get_vector_store()
        assert s2 is not s1 and s2.client is not s1.client and s2.client.api_key == "t2"

        monkeypatch.setattr(mod, "QDRANT_COLLECTION_NAME", "custom_col")
        monkeypatch.setattr(
            mod,
            "get_qdrant_client",
            lambda: MagicMock(scroll=MagicMock(return_value=([], None))),
        )
        mod.get_with_metadata(payload_filter=MagicMock(), limit=5)
        assert mod.get_vector_store().collection_name == "custom_col"
    finally:
        sys.modules.pop("vectordb.qdrant", None)
        if prev is not None:
            sys.modules["vectordb.qdrant"] = prev
