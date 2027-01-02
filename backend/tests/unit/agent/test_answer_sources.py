from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.documents import Document
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from qdrant_client import models

import agent.agent as agent_module
import agent.execute_agent as execute_agent_module
import agent.tools.tools as tools_module
from agent.agent import Agent
from agent.utils import get_answer_sources, get_document_source, get_quote

QUESTION = HumanMessage("How do I add an agent?")
READY = AIMessage("[READY]: answer now")
DOCS = Document(
    id="J_AGENTS-0",
    page_content="Agents run the steps of a build.",
    metadata={
        "parent_id": "J_AGENTS",
        "chunk_index": 0,
        "total_chunks": 1,
        "data_source": "jenkins_docs",
        "title": "Using agents",
        "path": "doc/book/using/using-agents/",
    },
)
DOCS_SOURCE = {
    "title": "Using agents",
    "url": "https://www.jenkins.io/doc/book/using/using-agents/"
    "#:~:text=Agents%20run%20the%20steps%20of%20a%20build.",
    "kind": "docs",
}


def search_result(*pages, text="docs"):
    artifact = [{"quote": None, "title": p, "url": f"https://{p}/"} for p in pages]
    return ToolMessage(text, artifact=artifact, tool_call_id="1")


@pytest.fixture
def search_finds(monkeypatch):
    """Makes the database return the given chunks for every search."""

    def find(chunks, stored=None):
        async def fake_retriever(**_):
            return [c.model_copy(deep=True) for c in chunks]

        def fake_get_with_metadata(payload_filter, limit=10):
            condition = payload_filter.must[0]
            return [
                models.Record(
                    id=c.id,
                    payload={"page_content": c.page_content, "metadata": c.metadata},
                )
                for c in stored or chunks
                if isinstance(condition, models.HasIdCondition)
                and c.id in condition.has_id
                or isinstance(condition, models.FieldCondition)
                and c.metadata["parent_id"] == condition.match.value
            ], None

        monkeypatch.setattr(tools_module, "ENABLE_RERANKING", False)
        monkeypatch.setattr(tools_module, "hybrid_retriever", fake_retriever)
        monkeypatch.setattr(tools_module, "get_with_metadata", fake_get_with_metadata)

    return find


async def search():
    tool = tools_module.get_tool_list(1, {}, "")[0]
    return await tool.ainvoke(
        {"name": tool.name, "args": {"query": "q"}, "id": "1", "type": "tool_call"}
    )


@pytest.mark.parametrize(
    "metadata, title, url, kind",
    [
        (
            {"title": "Using agents", "path": "doc/book/using/using-agents/"},
            "Using agents",
            "https://www.jenkins.io/doc/book/using/using-agents/",
            "docs",
        ),
        (
            {"title": "Using agents", "path": "/doc/book/using/using-agents/"},
            "Using agents",
            "https://www.jenkins.io/doc/book/using/using-agents/",
            "docs",
        ),
        (
            {"title": "Untitled", "path": "doc/pipeline/steps/zulip/"},
            "doc/pipeline/steps/zulip",
            "https://www.jenkins.io/doc/pipeline/steps/zulip/",
            "docs",
        ),
        ({"plugin_name": "git"}, "git", "https://plugins.jenkins.io/git/", "plugin"),
        (
            {"title": "Agent is offline", "url": "/t/agent-is-offline/7329/2"},
            "Agent is offline",
            "https://community.jenkins.io/t/agent-is-offline/7329/2",
            "forum",
        ),
        (
            {"title": "A thread", "post_id": "t3_1abcd", "reply_id": "t1_k2xyz"},
            "A thread",
            "https://www.reddit.com/comments/1abcd/_/k2xyz/",
            "reddit",
        ),
    ],
)
def test_source_has_the_title_link_and_kind_of_the_page(metadata, title, url, kind):
    source = get_document_source(Document(page_content="text", metadata=metadata))

    assert source == {"title": title, "url": url, "kind": kind, "quote": None}


def test_plugin_source_opens_the_plain_page_without_a_text_fragment():
    chunk = Document(
        page_content="Use this plugin to check out git repositories in Jenkins builds.",
        metadata={"plugin_name": "git"},
    )

    assert get_document_source(chunk) == {
        "title": "git",
        "url": "https://plugins.jenkins.io/git/",
        "kind": "plugin",
        "quote": None,
    }


@pytest.mark.parametrize(
    "metadata",
    [
        {"title": "A page", "url": ""},
        {"title": "Relative", "url": "t/agent-is-offline/7329"},
        {"title": "Full URL", "url": "https://evil.example/topic"},
        {"title": "Protocol relative", "url": "//evil.example/topic"},
    ],
)
def test_chunk_without_a_valid_address_has_no_source(metadata):
    chunk = Document(page_content="text", metadata=metadata)
    assert get_document_source(chunk) is None


@pytest.mark.parametrize(
    "text, quote",
    [
        ("Run\nsh\nto start a shell on the agent", "to start a shell on the agent"),
        ("Set the port:[[CODE_BLOCK_3]]Then restart", "Set the port:"),
        ("A made up summary of the page.===CR===\nThe real text", "The real text"),
        (" ".join(map(str, range(40))), "0 1 2 3 4 5 6 7 8 9 10 11"),
        ("Too short", None),
        ("", None),
    ],
)
def test_quote_is_text_that_stands_together_on_the_page(text, quote):
    assert get_quote(text) == quote


def test_page_is_listed_once_with_every_passage_marked():
    page = {
        "title": "Using agents",
        "url": "https://www.jenkins.io/doc/book/using/using-agents/",
        "kind": "docs",
    }
    found = [
        {**page, "quote": "Use a pre-built agent, please"},
        {**page, "quote": "Clone & check out"},
        {**page, "quote": "Clone & check out"},
    ]
    messages = [QUESTION, ToolMessage("docs", artifact=found, tool_call_id="1")]

    assert get_answer_sources(messages) == [
        {
            "title": "Using agents",
            "url": "https://www.jenkins.io/doc/book/using/using-agents/#:~:"
            "text=Use%20a%20pre%2Dbuilt%20agent%2C%20please"
            "&text=Clone%20%26%20check%20out",
            "kind": "docs",
        }
    ]


def test_only_searches_for_the_last_question_count():
    messages = [
        QUESTION,
        search_result("old"),
        AIMessage("An answer"),
        QUESTION,
        search_result("first"),
        ToolMessage("job details", tool_call_id="2"),
        search_result("second", "first"),
    ]

    assert [s["title"] for s in get_answer_sources(messages)] == ["first", "second"]


async def test_search_returns_the_page_without_changing_the_text(search_finds):
    search_finds([DOCS])
    message = await search()

    assert message.content == (
        "These documents might be useful to answer user question:\n"
        "DOCUMENT 0:\nAgents run the steps of a build.\n"
    )
    assert get_answer_sources([message]) == [DOCS_SOURCE]


async def test_code_block_gives_the_passage_it_belongs_to(search_finds):
    code = Document(
        id="CB_J_AGENTS_N_0-0",
        page_content="pipeline { agent any }",
        metadata={
            "parent_id": "CB_J_AGENTS_N_0",
            "chunk_index": 0,
            "total_chunks": 1,
            "data_source": "jenkins_docs",
            "related_id": DOCS.id,
        },
    )
    search_finds([code], stored=[code, DOCS])

    assert get_answer_sources([await search()]) == [DOCS_SOURCE]


@pytest.mark.parametrize(
    "messages, titles",
    [
        ([QUESTION, search_result("a", "b"), READY], ["a", "b"]),
        # The first result no longer fits in the prompt, so the model never sees it
        (
            [
                QUESTION,
                search_result("a", text="word " * 1500),
                search_result("b", text="word " * 1500),
                READY,
            ],
            ["b"],
        ),
        ([QUESTION, search_result("a"), AIMessage("[OUT_OF_SCOPE]: cooking")], None),
        ([QUESTION, search_result("a"), AIMessage("[MISSING_CONTEXT]: job")], None),
        ([QUESTION, READY], None),
    ],
)
async def test_sources_are_the_pages_the_answer_was_written_from(
    monkeypatch, messages, titles
):
    monkeypatch.setattr(agent_module, "FINAL_LLM_MAX_TOKENS", 4000)
    agent = Agent.__new__(Agent)
    agent.final_llm = AsyncMock()
    sent = []
    await agent.generate_final_response_node({"messages": messages}, {}, sent.append)

    assert [[s["title"] for s in event["sources"]] for event in sent] == (
        [titles] if titles else []
    )


@pytest.mark.parametrize("debug", [False, True])
@pytest.mark.parametrize("model_fails", [False, True])
async def test_agent_reports_the_sources_of_an_answer(
    monkeypatch, search_finds, debug, model_fails
):
    search_finds([DOCS])
    tool_call = {"name": "fetch_from_vectordb", "args": {"query": "q"}, "id": "1"}
    router = MagicMock()
    router.bind_tools.return_value.ainvoke = AsyncMock(
        side_effect=[AIMessage("", tool_calls=[tool_call]), AIMessage("")]
    )
    answers = iter([] if model_fails else ["An answer."])
    clients = [router, GenericFakeChatModel(messages=answers)]

    async def no_context(*_):
        return {}

    monkeypatch.setattr(agent_module, "get_llm_client", lambda **_: clients.pop(0))
    monkeypatch.setattr(tools_module, "fetch_context_from_db", no_context)
    monkeypatch.setattr(execute_agent_module, "DEBUG_MODE", debug)
    monkeypatch.setattr(execute_agent_module, "E2E_TEST", False)

    sources = []
    answer = [
        chunk
        async for chunk in execute_agent_module.execute_agent(
            "q", 1, None, InMemorySaver(), sources.extend
        )
    ]

    assert ("System Error" in "".join(answer)) == model_fails
    assert sources == ([] if model_fails else [DOCS_SOURCE])
