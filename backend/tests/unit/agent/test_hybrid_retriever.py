import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.documents import Document

from agent.tools import hybrid_retriever, tools


@pytest.fixture
def vector_store(monkeypatch):
    store = Mock(asimilarity_search=AsyncMock())
    monkeypatch.setattr(hybrid_retriever, "get_vector_store", Mock(return_value=store))
    return store


@pytest.fixture
def agent_tools():
    context = {"build_details": {"number": 42}}
    return {tool.name: tool for tool in tools.get_tool_list(7, context, "build failed")}


@pytest.fixture
def rerank(monkeypatch):
    rerank = Mock()
    monkeypatch.setattr(tools, "ENABLE_RERANKING", True)
    monkeypatch.setattr(tools, "get_reranked_documents", rerank)
    return rerank


async def test_search_failure_preserves_the_original_cause(vector_store):
    failure = TimeoutError("private host")
    vector_store.asimilarity_search.side_effect = failure

    with pytest.raises(hybrid_retriever.RetrievalError) as error:
        await hybrid_retriever.hybrid_retriever("pipeline")

    assert error.value.__cause__ is failure


async def test_cancelled_search_propagates(vector_store):
    vector_store.asimilarity_search.side_effect = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await hybrid_retriever.hybrid_retriever("pipeline")


@pytest.mark.parametrize("stage", ["initialization", "search"])
async def test_retrieval_failure_is_reported_by_both_tools(
    stage, vector_store, agent_tools, rerank, capsys
):
    if stage == "initialization":
        failure = ConnectionError("private host")
        hybrid_retriever.get_vector_store.side_effect = failure
    else:
        failure = TimeoutError("private host")
        vector_store.asimilarity_search.side_effect = failure

    build = await agent_tools["get_build_details"].ainvoke(
        {"log_search_query": "error"}
    )
    assert repr(failure) in capsys.readouterr().out
    assert json.loads(build) == {
        "build_details": {"number": 42},
        "build_logs": "Error retrieving logs: vector database retrieval failed.",
    }
    docs = await agent_tools["fetch_from_vectordb"].ainvoke({"query": "pipeline"})
    assert repr(failure) in capsys.readouterr().out
    assert docs == "Error retrieving documents: vector database retrieval failed."
    rerank.assert_not_called()


async def test_successful_search_with_no_matches(vector_store, agent_tools, rerank):
    vector_store.asimilarity_search.return_value = []

    assert (
        await tools.get_build_logs(7, "error")
        == "No relevant logs found for the given query."
    )
    docs = await agent_tools["fetch_from_vectordb"].ainvoke({"query": "pipeline"})
    assert docs == "No relevant documents found for the given query."
    rerank.assert_not_called()


async def test_matching_logs_are_still_returned(vector_store):
    vector_store.asimilarity_search.return_value = [
        Document(page_content="Build failed")
    ]

    assert await tools.get_build_logs(7, "error") == "--- LOG CHUNK 1 ---\nBuild failed"
