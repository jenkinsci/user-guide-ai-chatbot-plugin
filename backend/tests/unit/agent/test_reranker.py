import asyncio
import threading
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import requests
from langchain_core.documents import Document

from agent import reranker


@pytest.fixture
def sample_documents():
    return [
        Document(page_content="First document"),
        Document(page_content="Second document"),
        Document(page_content="Third document"),
    ]


@pytest.fixture
def configure_reranker(monkeypatch):
    def _configure(
        provider="infinity",
        base_url="http://localhost:7997/",
        model_name="baai/bge-reranker-v2-m3",
        api_key="test-key",
    ):
        monkeypatch.setattr(reranker, "RERANKER_PROVIDER", provider)
        monkeypatch.setattr(reranker, "RERANKER_BASE_URL", base_url)
        monkeypatch.setattr(reranker, "RERANKER_MODEL_NAME", model_name)
        monkeypatch.setattr(reranker, "RERANKER_API_KEY", api_key)

    return _configure


def _mock_response(payload, status_error=None):
    response = MagicMock()
    response.raise_for_status.side_effect = status_error
    response.json.return_value = payload
    return response


@pytest.mark.parametrize("provider", ["infinity", "cohere", "jina"])
def test_standard_providers_results_and_sorting(
    configure_reranker, sample_documents, provider
):
    configure_reranker(provider=provider, base_url="http://reranker.local/")
    payload = {
        "data": [],
        "results": [
            {"index": 0, "relevance_score": 0.25},
            {"index": 2, "relevance_score": 0.91},
            {"index": 1, "relevance_score": 0.64},
        ],
    }

    with patch(
        "agent.reranker.requests.post", return_value=_mock_response(payload)
    ) as mock_post:
        results = reranker.get_reranked_documents("jenkins pipeline", sample_documents)

    mock_post.assert_called_once_with(
        url="http://reranker.local/rerank",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer test-key",
        },
        json={
            "model": "baai/bge-reranker-v2-m3",
            "query": "jenkins pipeline",
            "documents": ["First document", "Second document", "Third document"],
            "return_documents": False,
        },
        timeout=30,
    )
    assert [r["index"] for r in results] == [2, 1, 0]
    assert [r["document"] for r in results] == [
        sample_documents[2],
        sample_documents[1],
        sample_documents[0],
    ]


def test_voyage_reads_data_key(configure_reranker, sample_documents):
    configure_reranker(
        provider="voyage",
        base_url="https://api.voyageai.com/v1",
        model_name="rerank-2.5",
        api_key="voyage-key",
    )
    payload = {
        "object": "list",
        "data": [
            {"index": 1, "relevance_score": 0.42},
            {"index": 0, "relevance_score": 0.88},
        ],
    }

    with patch(
        "agent.reranker.requests.post", return_value=_mock_response(payload)
    ) as mock_post:
        results = reranker.get_reranked_documents("jenkins agents", sample_documents)

    assert mock_post.call_args.kwargs["url"] == "https://api.voyageai.com/v1/rerank"
    assert [r["index"] for r in results] == [0, 1]
    assert [r["document"] for r in results] == [
        sample_documents[0],
        sample_documents[1],
    ]


def test_tei_payload_and_sorting(configure_reranker, sample_documents):
    configure_reranker(provider="tei", base_url="http://tei.local:8080", api_key="")
    payload = [
        {"index": 2, "score": -1.5},
        {"index": 0, "score": -0.2},
        {"index": 1, "score": 1.75},
    ]

    with patch(
        "agent.reranker.requests.post", return_value=_mock_response(payload)
    ) as mock_post:
        results = reranker.get_reranked_documents("dockerfile", sample_documents)

    mock_post.assert_called_once_with(
        url="http://tei.local:8080/rerank",
        headers={"Content-Type": "application/json"},
        json={
            "query": "dockerfile",
            "texts": ["First document", "Second document", "Third document"],
        },
        timeout=30,
    )
    assert [r["index"] for r in results] == [1, 0, 2]
    assert [r["score"] for r in results] == [1.75, -0.2, -1.5]


@pytest.mark.parametrize(
    "base_url, expected_url",
    [
        ("http://localhost:7997/", "http://localhost:7997/rerank"),
        ("http://localhost:7997", "http://localhost:7997/rerank"),
    ],
)
def test_base_url_joining(configure_reranker, sample_documents, base_url, expected_url):
    configure_reranker(provider="cohere", base_url=base_url)

    with patch(
        "agent.reranker.requests.post",
        return_value=_mock_response({"results": []}),
    ) as mock_post:
        reranker.get_reranked_documents("query", sample_documents)

    assert mock_post.call_args.kwargs["url"] == expected_url


def test_empty_documents_skips_http_call(configure_reranker):
    configure_reranker(provider="infinity")

    with patch("agent.reranker.requests.post") as mock_post:
        assert reranker.get_reranked_documents("query", []) == []

    mock_post.assert_not_called()


@pytest.mark.parametrize("docs_empty", [False, True])
def test_unsupported_provider_raises_value_error(
    configure_reranker, sample_documents, docs_empty
):
    configure_reranker(provider="unknown")
    docs = [] if docs_empty else sample_documents

    with patch("agent.reranker.requests.post") as mock_post:
        with pytest.raises(ValueError, match="Unsupported provider format"):
            reranker.get_reranked_documents("query", docs)

    mock_post.assert_not_called()


def test_request_and_http_errors_raise_api_request_failed(
    configure_reranker, sample_documents
):
    configure_reranker(provider="infinity")

    with patch(
        "agent.reranker.requests.post",
        side_effect=requests.exceptions.Timeout("timed out"),
    ):
        with pytest.raises(Exception, match="API request failed"):
            reranker.get_reranked_documents("query", sample_documents)

    with patch(
        "agent.reranker.requests.post",
        return_value=_mock_response(
            {}, status_error=requests.exceptions.HTTPError("502")
        ),
    ):
        with pytest.raises(Exception, match="API request failed"):
            reranker.get_reranked_documents("query", sample_documents)


@pytest.mark.parametrize(
    "provider, payload",
    [
        ("infinity", []),
        ("infinity", {"results": None}),
        ("voyage", {"results": [{"index": 0, "relevance_score": 0.9}]}),
        ("tei", {"error": "bad payload"}),
    ],
)
def test_unexpected_response_shapes_return_empty(
    configure_reranker, sample_documents, provider, payload
):
    configure_reranker(provider=provider)

    with patch("agent.reranker.requests.post", return_value=_mock_response(payload)):
        assert reranker.get_reranked_documents("query", sample_documents) == []


@pytest.mark.parametrize(
    "provider, score_key",
    [
        ("infinity", "relevance_score"),
        ("voyage", "relevance_score"),
        ("tei", "score"),
    ],
)
def test_ignores_invalid_indices_and_handles_none_or_bad_scores(
    configure_reranker, sample_documents, provider, score_key
):
    configure_reranker(provider=provider)
    items = [
        "bad-item",
        {"index": -1, score_key: 0.99},
        {"index": 3, score_key: 0.99},
        {"index": None, score_key: 0.99},
        {"index": True, score_key: 0.99},
        {"index": "1", score_key: 0.99},
        {"index": 0, score_key: float("nan")},
        {"index": 2, score_key: None},
        {"index": 1, score_key: 0.75},
    ]
    payload = (
        items
        if provider == "tei"
        else {"data" if provider == "voyage" else "results": items}
    )

    with patch("agent.reranker.requests.post", return_value=_mock_response(payload)):
        results = reranker.get_reranked_documents("query", sample_documents)

    assert results == [
        {"index": 1, "score": 0.75, "document": sample_documents[1]},
        {"index": 2, "score": 0.0, "document": sample_documents[2]},
    ]


@pytest.fixture
def vectordb_tool_setup(monkeypatch):
    monkeypatch.setenv("EMBEDDING_SIZE", "384")
    monkeypatch.setenv("POSTGRES_URL", "postgresql+asyncpg://localhost/test")
    with (
        patch("langchain_huggingface.HuggingFaceEmbeddings"),
        patch("langchain_qdrant.FastEmbedSparse"),
    ):
        from agent.tools import tools as tools_module

    docs = [
        Document(
            page_content="chunk 0",
            metadata={
                "parent_id": "p0",
                "chunk_index": 0,
                "total_chunks": 1,
                "data_source": "jenkins_docs",
            },
        ),
        Document(
            page_content="chunk 1",
            metadata={
                "parent_id": "p1",
                "chunk_index": 0,
                "total_chunks": 1,
                "data_source": "jenkins_docs",
            },
        ),
    ]

    monkeypatch.setattr(tools_module, "ENABLE_RERANKING", True)
    monkeypatch.setattr(
        tools_module, "hybrid_retriever", AsyncMock(return_value=list(docs))
    )

    async def fake_retrieve_chunk_context(chunk, retrieval_type, useful_cb):
        return chunk.page_content, []

    monkeypatch.setattr(
        tools_module, "retrieve_chunk_context", fake_retrieve_chunk_context
    )

    vectordb_tool = tools_module.get_tool_list(
        chat_id=1, context={}, user_query="how to configure agent"
    )[0]
    return tools_module, vectordb_tool


@pytest.mark.asyncio
async def test_fetch_from_vectordb_fallback_behavior(
    monkeypatch, capsys, vectordb_tool_setup
):
    tools_module, vectordb_tool = vectordb_tool_setup

    # Empty reranked output falls back to original order instead of dropping documents
    monkeypatch.setattr(tools_module, "get_reranked_documents", lambda q, d: [])
    empty_fallback = await vectordb_tool.ainvoke({"query": "agent"})
    assert empty_fallback.index("chunk 0") < empty_fallback.index("chunk 1")
    assert (
        "Reranker returned no usable results, keeping retriever order"
        in capsys.readouterr().out
    )

    # Exception falls back to original order
    monkeypatch.setattr(
        tools_module,
        "get_reranked_documents",
        MagicMock(side_effect=RuntimeError("down")),
    )
    error_fallback = await vectordb_tool.ainvoke({"query": "agent"})
    assert error_fallback.index("chunk 0") < error_fallback.index("chunk 1")
    assert "Reranking failed, keeping retriever order: down" in capsys.readouterr().out

    # Non-empty reranked output reorders documents
    monkeypatch.setattr(
        tools_module,
        "get_reranked_documents",
        lambda q, d: [
            {"index": 1, "score": 0.9, "document": d[1]},
            {"index": 0, "score": 0.1, "document": d[0]},
        ],
    )
    reranked_output = await vectordb_tool.ainvoke({"query": "agent"})
    assert reranked_output.index("chunk 1") < reranked_output.index("chunk 0")

    # Empty retrieval skips reranker call
    monkeypatch.setattr(tools_module, "hybrid_retriever", AsyncMock(return_value=[]))
    rerank_spy = MagicMock()
    monkeypatch.setattr(tools_module, "get_reranked_documents", rerank_spy)
    assert (
        await vectordb_tool.ainvoke({"query": "agent"})
        == "These documents might be useful to answer user question:\n"
    )
    rerank_spy.assert_not_called()


@pytest.mark.asyncio
async def test_fetch_from_vectordb_runs_reranker_off_event_loop(
    monkeypatch, vectordb_tool_setup
):
    tools_module, vectordb_tool = vectordb_tool_setup

    loop_thread_id = threading.get_ident()
    worker_thread_ids: list[int] = []
    reranker_started = threading.Event()
    allow_reranker_finish = threading.Event()

    def blocking_rerank(query, documents):
        worker_thread_ids.append(threading.get_ident())
        reranker_started.set()
        assert allow_reranker_finish.wait(timeout=2)
        return [
            {"index": 1, "score": 0.9, "document": documents[1]},
            {"index": 0, "score": 0.1, "document": documents[0]},
        ]

    monkeypatch.setattr(tools_module, "get_reranked_documents", blocking_rerank)

    ticker_ran = False
    tool_task = asyncio.create_task(vectordb_tool.ainvoke({"query": "agent"}))

    async def concurrent_ticker():
        nonlocal ticker_ran
        while not reranker_started.is_set() and not tool_task.done():
            await asyncio.sleep(0.001)
        if reranker_started.is_set():
            ticker_ran = True
            allow_reranker_finish.set()

    result, _ = await asyncio.gather(tool_task, concurrent_ticker())

    assert ticker_ran is True
    assert len(worker_thread_ids) == 1
    assert worker_thread_ids[0] != loop_thread_id
    assert result.index("chunk 1") < result.index("chunk 0")
