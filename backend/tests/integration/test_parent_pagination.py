from unittest.mock import patch
from uuid import UUID

import pytest
from langchain_core.documents import Document
from qdrant_client import QdrantClient, models


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [10, 11, 25])
async def test_parent_keeps_hit_and_orders_all_pages(monkeypatch, size):
    # Importing the agent initializes embedding models and a database engine.
    # This test only needs metadata retrieval, with no external services.
    monkeypatch.setenv("EMBEDDING_SIZE", "384")
    monkeypatch.setenv("POSTGRES_URL", "postgresql+asyncpg://localhost/test")
    with (
        patch("langchain_huggingface.HuggingFaceEmbeddings"),
        patch("langchain_qdrant.FastEmbedSparse"),
    ):
        from agent.tools.tools import retrieve_chunk_context
        from vectordb import qdrant

    monkeypatch.setattr(qdrant, "QDRANT_COLLECTION_NAME", "test_parent")
    client = QdrantClient(":memory:")
    monkeypatch.setattr(qdrant, "get_qdrant_client", lambda: client)
    client.create_collection(qdrant.QDRANT_COLLECTION_NAME, vectors_config={})
    points = []
    for index in range(size):
        # Reverse ID order so the matching first passage is fetched last.
        points.append(
            models.PointStruct(
                id=str(UUID(int=size - index)),
                vector={},
                payload={
                    "page_content": f"passage {index}",
                    "metadata": {
                        "parent_id": "answer",
                        "chunk_index": index,
                        "total_chunks": size,
                        "data_source": "discourse_topics",
                    },
                },
            )
        )
    client.upsert(qdrant.QDRANT_COLLECTION_NAME, points)
    hit = Document(**points[0].payload)
    text, _ = await retrieve_chunk_context(hit, "parent", useful_cb=None)
    assert text.splitlines() == [f"passage {i}" for i in range(size)]
    if size == 25:
        middle = Document(**points[12].payload)
        window, _ = await retrieve_chunk_context(middle, "window", useful_cb=None)
        assert window.splitlines() == [f"passage {i}" for i in range(9, 16)]
    client.close()
