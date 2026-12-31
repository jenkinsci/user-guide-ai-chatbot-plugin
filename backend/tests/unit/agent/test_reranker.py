import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import requests
from langchain_core.documents import Document

from agent import reranker
from agent.tools import tools as tools_module


def _make_response(payload, raise_error=None):
    response = MagicMock()
    if raise_error is not None:
        response.raise_for_status.side_effect = raise_error
    else:
        response.raise_for_status.return_value = None
    response.json.return_value = payload
    return response


def _sample_docs():
    return [
        Document(page_content="doc zero", metadata={"data_source": "jenkins_docs"}),
        Document(page_content="doc one", metadata={"data_source": "jenkins_docs"}),
        Document(page_content="doc two", metadata={"data_source": "jenkins_docs"}),
    ]


@pytest.mark.parametrize("provider", ["infinity", "cohere", "jina"])
def test_dict_providers_use_results_and_sort_descending(monkeypatch, provider):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", provider)
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.example.com/v2/")
    monkeypatch.setattr(reranker, "RERANKER_MODEL_NAME", "rerank-model")
    monkeypatch.setattr(reranker, "RERANKER_API_KEY", "secret")

    payload = {
        "results": [
            {"index": 0, "relevance_score": 0.2},
            {"index": 2, "relevance_score": 0.9},
            {"index": 1, "relevance_score": 0.5},
        ]
    }

    with patch(
        "agent.reranker.requests.post", return_value=_make_response(payload)
    ) as mock_post:
        result = reranker.get_reranked_documents("query", docs)

    assert [item["index"] for item in result] == [2, 1, 0]
    assert [item["document"] for item in result] == [docs[2], docs[1], docs[0]]
    assert mock_post.call_args.kwargs["url"] == "https://api.example.com/v2/rerank"
    assert mock_post.call_args.kwargs["timeout"] == reranker.REQUEST_TIMEOUT_SECONDS
    assert mock_post.call_args.kwargs["headers"]["Authorization"] == "Bearer secret"
    assert mock_post.call_args.kwargs["json"]["documents"] == [
        d.page_content for d in docs
    ]


def test_voyage_uses_data_key_instead_of_results(monkeypatch):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "voyage")
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.voyageai.com/v1")

    payload = {
        "data": [
            {"index": 1, "relevance_score": 0.3},
            {"index": 0, "relevance_score": 0.8},
        ]
    }

    with patch(
        "agent.reranker.requests.post", return_value=_make_response(payload)
    ) as mock_post:
        result = reranker.get_reranked_documents("query", docs)

    assert [item["index"] for item in result] == [0, 1]
    assert [item["document"] for item in result] == [docs[0], docs[1]]
    assert mock_post.call_args.kwargs["url"] == "https://api.voyageai.com/v1/rerank"


def test_tei_provider_uses_texts_and_sorts_descending(monkeypatch):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "tei")
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "http://localhost:8080")
    monkeypatch.setattr(reranker, "RERANKER_API_KEY", "")

    payload = [
        {"index": 0, "score": 0.1},
        {"index": 1, "score": 0.95},
    ]

    with patch(
        "agent.reranker.requests.post", return_value=_make_response(payload)
    ) as mock_post:
        result = reranker.get_reranked_documents("query", docs)

    assert [item["index"] for item in result] == [1, 0]
    assert [item["document"] for item in result] == [docs[1], docs[0]]
    assert mock_post.call_args.kwargs["url"] == "http://localhost:8080/rerank"
    assert mock_post.call_args.kwargs["json"] == {
        "query": "query",
        "texts": [d.page_content for d in docs],
    }
    assert "Authorization" not in mock_post.call_args.kwargs["headers"]


@pytest.mark.parametrize(
    "base_url,expected_url",
    [
        ("https://api.cohere.ai/v2", "https://api.cohere.ai/v2/rerank"),
        ("https://api.cohere.ai/v2/", "https://api.cohere.ai/v2/rerank"),
        ("https://api.cohere.ai/v2///", "https://api.cohere.ai/v2/rerank"),
    ],
)
def test_url_joining_handles_trailing_slash(monkeypatch, base_url, expected_url):
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "cohere")
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", base_url)

    with patch(
        "agent.reranker.requests.post",
        return_value=_make_response({"results": []}),
    ) as mock_post:
        reranker.get_reranked_documents("query", _sample_docs())

    assert mock_post.call_args.kwargs["url"] == expected_url


def test_request_exception_is_raised_with_context(monkeypatch):
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "cohere")
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.cohere.ai/v2")

    with patch(
        "agent.reranker.requests.post",
        side_effect=requests.exceptions.Timeout("timed out"),
    ):
        with pytest.raises(Exception, match="API request failed: timed out"):
            reranker.get_reranked_documents("query", _sample_docs())


@pytest.mark.parametrize("provider", ["cohere", "voyage", "tei"])
def test_empty_documents_returns_empty_without_http_call(monkeypatch, provider):
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", provider)

    with patch("agent.reranker.requests.post") as mock_post:
        assert reranker.get_reranked_documents("query", []) == []

    mock_post.assert_not_called()


def test_invalid_provider_raises_even_with_empty_documents(monkeypatch):
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "unknown-provider")

    with pytest.raises(ValueError, match="Unsupported provider format"):
        reranker.get_reranked_documents("query", [])


@pytest.mark.parametrize("provider,key", [("cohere", "results"), ("tei", None)])
def test_invalid_indices_are_ignored(monkeypatch, provider, key):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", provider)
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.example.com")

    score_key = "relevance_score" if key else "score"
    items = [
        {"index": -1, score_key: 0.9},
        {"index": 3, score_key: 0.9},
        {"index": None, score_key: 0.9},
        {"index": True, score_key: 0.9},
        {"index": False, score_key: 0.9},
        {"index": "1", score_key: 0.9},
        {"index": 2, score_key: 0.7},
    ]
    payload = {key: items} if key else items

    with patch("agent.reranker.requests.post", return_value=_make_response(payload)):
        result = reranker.get_reranked_documents("query", docs)

    assert [item["index"] for item in result] == [2]


def test_unexpected_response_shape_returns_empty(monkeypatch):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.example.com")

    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "cohere")
    with patch("agent.reranker.requests.post", return_value=_make_response([])):
        assert reranker.get_reranked_documents("query", docs) == []

    with patch(
        "agent.reranker.requests.post",
        return_value=_make_response({"results": "bad"}),
    ):
        assert reranker.get_reranked_documents("query", docs) == []

    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "tei")
    with patch("agent.reranker.requests.post", return_value=_make_response({})):
        assert reranker.get_reranked_documents("query", docs) == []


def test_none_and_nan_scores_default_to_zero(monkeypatch):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "cohere")
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.example.com")

    payload = {
        "results": [
            {"index": 0, "relevance_score": None},
            {"index": 1, "relevance_score": float("nan")},
            {"index": 2, "relevance_score": 0.5},
        ]
    }

    with patch("agent.reranker.requests.post", return_value=_make_response(payload)):
        result = reranker.get_reranked_documents("query", docs)

    assert [item["index"] for item in result] == [2, 0, 1]
    assert [item["score"] for item in result] == [0.5, 0.0, 0.0]


def test_infinite_scores_default_to_zero(monkeypatch):
    docs = _sample_docs()
    monkeypatch.setattr(reranker, "RERANKER_PROVIDER", "cohere")
    monkeypatch.setattr(reranker, "RERANKER_BASE_URL", "https://api.example.com")

    payload = {
        "results": [
            {"index": 0, "relevance_score": float("inf")},
            {"index": 1, "relevance_score": float("-inf")},
            {"index": 2, "relevance_score": 0.5},
        ]
    }

    with patch("agent.reranker.requests.post", return_value=_make_response(payload)):
        result = reranker.get_reranked_documents("query", docs)

    assert [item["index"] for item in result] == [2, 0, 1]
    assert [item["score"] for item in result] == [0.5, 0.0, 0.0]


def test_fetch_from_vectordb_falls_back_on_empty_rerank_result(monkeypatch):
    docs = _sample_docs()
    monkeypatch.setattr(tools_module, "ENABLE_RERANKING", True)

    tool = next(
        t
        for t in tools_module.get_tool_list(1, {}, "user question")
        if t.name == "fetch_from_vectordb"
    )

    with (
        patch.object(
            tools_module, "hybrid_retriever", new=AsyncMock(return_value=docs)
        ),
        patch.object(tools_module, "get_reranked_documents", return_value=[]),
        patch.object(
            tools_module,
            "retrieve_chunk_context",
            new=AsyncMock(side_effect=lambda d, *_a, **_kw: (d.page_content, [])),
        ),
    ):
        output = asyncio.run(tool.ainvoke({"query": "jenkins pipeline"}))

    assert "DOCUMENT 0:\ndoc zero" in output
    assert "DOCUMENT 1:\ndoc one" in output
    assert "DOCUMENT 2:\ndoc two" in output
