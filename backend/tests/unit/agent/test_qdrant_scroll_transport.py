"""Use the actual metadata cache and Qdrant parser with an offline HTTP boundary."""

import asyncio
import importlib.util
from pathlib import Path
import threading

import httpx
from langchain_core.documents import Document
import pytest
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from agent.tools import tools as tools_mod


@pytest.fixture
def metadata_module(monkeypatch):
    # Agent conftest installs a vector DB stub. Load the real source separately
    # without changing that shared stub or initializing embedding models.
    import dotenv
    import langchain_huggingface
    import langchain_qdrant

    monkeypatch.setattr(dotenv, "load_dotenv", lambda: None)
    monkeypatch.setattr(
        langchain_huggingface, "HuggingFaceEmbeddings", lambda **kw: None
    )
    monkeypatch.setattr(langchain_qdrant, "FastEmbedSparse", lambda **kw: None)
    monkeypatch.setenv("EMBEDDING_SIZE", "384")
    monkeypatch.setenv("QDRANT_HOST", "qdrant-fixture.invalid")
    monkeypatch.setenv("QDRANT_PORT", "6333")
    monkeypatch.setenv("QDRANT_SSL", "false")
    monkeypatch.setenv("QDRANT_SECRET_KEY", "")
    monkeypatch.setenv("QDRANT_COLLECTION_NAME", "fixture")
    source = Path(__file__).resolve().parents[3] / "vectordb" / "qdrant.py"
    spec = importlib.util.spec_from_file_location("vectordb._scroll_fixture", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(tools_mod, "get_with_metadata", module.get_with_metadata)
    yield module
    module.get_qdrant_client.cache_clear()
    module.get_vector_store.cache_clear()


def chunk():
    return Document(
        page_content="fixture",
        metadata={
            "parent_id": "doc",
            "chunk_index": 0,
            "total_chunks": 1,
            "data_source": "jenkins_docs",
        },
    )


async def test_cold_metadata_cache_shared_by_concurrent_worker_scrolls(
    metadata_module, monkeypatch
):
    # Stay below the default executor's minimum size, including small CI agents.
    workers = 4
    barrier = threading.Barrier(workers)
    loop_thread = threading.get_ident()
    construction_threads = []
    scroll_threads = []

    def respond(request):
        assert request.url.path == "/collections/fixture/points/scroll"
        scroll_threads.append(threading.get_ident())
        barrier.wait(timeout=10)
        return httpx.Response(
            200,
            json={
                "result": {"points": [], "next_page_offset": None},
                "status": "ok",
                "time": 0,
            },
        )

    def construct(**kwargs):
        construction_threads.append(threading.get_ident())
        return QdrantClient(
            **kwargs, check_compatibility=False, transport=httpx.MockTransport(respond)
        )

    monkeypatch.setattr(metadata_module, "QdrantClient", construct)
    assert metadata_module.get_qdrant_client.cache_info().currsize == 0
    try:
        results = await asyncio.gather(
            *[
                tools_mod.retrieve_chunk_context(chunk(), "window", None)
                for _ in range(workers)
            ]
        )
        assert all(result == ("", []) for result in results)
        assert len(construction_threads) == 1
        assert len(scroll_threads) == workers
        assert len(set(scroll_threads)) == workers
        assert loop_thread not in construction_threads + scroll_threads
        assert metadata_module.get_qdrant_client.cache_info().currsize == 1
    finally:
        barrier.abort()
        if metadata_module.get_qdrant_client.cache_info().currsize:
            metadata_module.get_qdrant_client().close()


@pytest.mark.parametrize("failure", ["http_500", "connection_refused"])
async def test_qdrant_transport_failure_propagates_through_worker(
    metadata_module, monkeypatch, failure
):
    loop_thread = threading.get_ident()
    request_threads = []

    def respond(request):
        request_threads.append(threading.get_ident())
        if failure == "http_500":
            return httpx.Response(500, json={"status": {"error": "fixture failure"}})
        raise httpx.ConnectError("fixture connection refused", request=request) from (
            ConnectionRefusedError("synthetic refused connection")
        )

    client = QdrantClient(
        url="http://qdrant-fixture.invalid",
        check_compatibility=False,
        transport=httpx.MockTransport(respond),
    )
    monkeypatch.setattr(metadata_module, "QdrantClient", lambda **kwargs: client)
    expected = (
        UnexpectedResponse if failure == "http_500" else ResponseHandlingException
    )
    try:
        with pytest.raises(expected) as caught:
            await tools_mod.retrieve_chunk_context(chunk(), "window", None)
        if failure == "http_500":
            assert caught.value.status_code == 500
        else:
            assert isinstance(caught.value.source, httpx.ConnectError)
            assert isinstance(caught.value.source.__cause__, ConnectionRefusedError)
        assert request_threads and loop_thread not in request_threads
    finally:
        client.close()
