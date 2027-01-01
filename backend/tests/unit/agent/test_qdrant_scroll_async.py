import asyncio
import threading
import time
from typing import Any

import pytest
from langchain_core.documents import Document
from qdrant_client import models
from qdrant_client.conversions.common_types import Record

from agent.tools import tools as tools_mod
from agent.tools.tools import get_tool_list, retrieve_chunk_context


def _make_record(record_id: str, page_content: str, metadata: dict[str, Any]) -> Record:
    return Record(
        id=record_id,
        payload={
            "page_content": page_content,
            "metadata": dict(metadata),
        },
    )


def _get_fetch_tool():
    for tool_obj in get_tool_list(1, {}, "how to configure pipeline"):
        if tool_obj.name == "fetch_from_vectordb":
            return tool_obj
    raise AssertionError("fetch_from_vectordb tool not found in get_tool_list")


def _classify_call(payload_filter: models.Filter, limit: int) -> str:
    if limit == 1:
        return "site3"
    if limit == 100:
        return "site2"
    return "site1"


async def _wait_until_set(event: threading.Event, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not event.is_set():
        if time.monotonic() >= deadline:
            raise TimeoutError("Timed out waiting for worker thread to enter stub")
        await asyncio.sleep(0.002)


@pytest.mark.parametrize(
    ("scenario", "target_site"),
    [
        ("code_blocks", "site3"),
        ("jenkins_docs_window", "site1"),
        ("discourse_topics_parent", "site1"),
        ("jenkins_docs_window", "site2"),
    ],
)
async def test_get_with_metadata_does_not_block_event_loop_and_runs_in_worker_thread(
    monkeypatch, scenario: str, target_site: str
):
    monkeypatch.setattr(tools_mod, "ENABLE_RERANKING", False)
    loop_thread_id = threading.get_ident()

    started_event = threading.Event()
    release_event = threading.Event()
    call_records: list[tuple[str, int]] = []

    async def fake_hybrid_retriever(query: str, payload_filter: models.Filter, k: int):
        if scenario == "code_blocks":
            return [
                Document(
                    id="cb-hit-1",
                    page_content="pipeline { agent any }",
                    metadata={
                        "data_source": "code_blocks",
                        "parent_id": "cb-1",
                        "chunk_index": 0,
                        "related_id": "prose-1",
                    },
                )
            ]
        if scenario == "jenkins_docs_window":
            return [
                Document(
                    id="prose-1",
                    page_content="Intro [[CODE_BLOCK_0]]",
                    metadata={
                        "data_source": "jenkins_docs",
                        "parent_id": "doc-1",
                        "chunk_index": 0,
                        "total_chunks": 2,
                        "cb_ids": ["cb-1"],
                    },
                )
            ]
        return [
            Document(
                id="topic-1",
                page_content="Topic part 1",
                metadata={
                    "data_source": "discourse_topics",
                    "parent_id": "topic-parent-1",
                    "chunk_index": 0,
                    "total_chunks": 2,
                },
            )
        ]

    def gated_get_with_metadata(
        payload_filter: models.Filter, limit: int = 10, offset: int = 0
    ):
        site = _classify_call(payload_filter, limit)
        call_records.append((site, threading.get_ident()))
        if site == target_site:
            started_event.set()
            assert release_event.wait(timeout=5.0), "release_event timed out"

        if site == "site3":
            return (
                [
                    _make_record(
                        "prose-1",
                        "Intro [[CODE_BLOCK_0]]",
                        {
                            "data_source": "jenkins_docs",
                            "parent_id": "doc-1",
                            "chunk_index": 0,
                            "total_chunks": 2,
                            "cb_ids": ["cb-1"],
                        },
                    )
                ],
                None,
            )
        if site == "site1":
            if scenario == "discourse_topics_parent":
                return (
                    [
                        _make_record(
                            "topic-1",
                            "Topic part 1",
                            {
                                "data_source": "discourse_topics",
                                "parent_id": "topic-parent-1",
                                "chunk_index": 0,
                                "total_chunks": 2,
                            },
                        )
                    ],
                    None,
                )
            return (
                [
                    _make_record(
                        "prose-1",
                        "Intro [[CODE_BLOCK_0]]",
                        {
                            "data_source": "jenkins_docs",
                            "parent_id": "doc-1",
                            "chunk_index": 0,
                            "total_chunks": 2,
                            "cb_ids": ["cb-1"],
                        },
                    )
                ],
                None,
            )
        return (
            [
                _make_record(
                    "cb-chunk-0",
                    "pipeline { agent any }",
                    {
                        "data_source": "code_blocks",
                        "parent_id": "cb-1",
                        "chunk_index": 0,
                        "cb_index": 0,
                    },
                )
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "hybrid_retriever", fake_hybrid_retriever)
    monkeypatch.setattr(tools_mod, "get_with_metadata", gated_get_with_metadata)

    fetch_tool = _get_fetch_tool()
    ticks_while_blocked = 0
    stop_heartbeat = asyncio.Event()

    async def heartbeat():
        nonlocal ticks_while_blocked
        while not stop_heartbeat.is_set():
            ticks_while_blocked += 1
            await asyncio.sleep(0.005)

    heartbeat_task = asyncio.create_task(heartbeat())
    fetch_task = asyncio.create_task(fetch_tool.ainvoke({"query": "pipeline"}))
    try:
        await _wait_until_set(started_event)
        before_ticks = ticks_while_blocked
        deadline = time.monotonic() + 2.0
        while ticks_while_blocked - before_ticks < 6:
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.005)

        assert ticks_while_blocked - before_ticks >= 6
        assert not fetch_task.done()
    finally:
        release_event.set()
        stop_heartbeat.set()
        await asyncio.gather(heartbeat_task, return_exceptions=True)

    result = await fetch_task
    assert "DOCUMENT 0:" in result
    assert any(site == target_site for site, _ in call_records)
    for site, worker_tid in call_records:
        assert (
            worker_tid != loop_thread_id
        ), f"{site} executed on event loop thread instead of worker thread"


async def test_output_equivalence_and_parameter_forwarding(monkeypatch):
    monkeypatch.setattr(tools_mod, "ENABLE_RERANKING", False)
    recorded_calls: list[dict[str, Any]] = []

    async def fake_hybrid_retriever(query: str, payload_filter: models.Filter, k: int):
        return [
            Document(
                id="cb-hit",
                page_content="ignored",
                metadata={
                    "data_source": "code_blocks",
                    "parent_id": "cb-10",
                    "chunk_index": 2,
                    "related_id": "doc-101",
                },
            ),
            Document(
                id="topic-hit",
                page_content="ignored",
                metadata={
                    "data_source": "discourse_topics",
                    "parent_id": "topic-77",
                    "chunk_index": 1,
                    "total_chunks": 2,
                },
            ),
        ]

    def fake_get_with_metadata(**kwargs):
        recorded_calls.append(kwargs)
        call_num = len(recorded_calls)
        if call_num == 1:
            # Site 3: related_id lookup
            return (
                [
                    _make_record(
                        "doc-101",
                        "Context===CR===Hello world ",
                        {
                            "data_source": "jenkins_docs",
                            "parent_id": "doc-parent",
                            "chunk_index": 1,
                            "total_chunks": 3,
                            "cb_ids": ["cb-10"],
                        },
                    )
                ],
                None,
            )
        if call_num == 2:
            # Site 1 (window)
            return (
                [
                    _make_record(
                        "doc-102",
                        "Context===CR===world [[CODE_BLOCK_0]] end",
                        {
                            "data_source": "jenkins_docs",
                            "parent_id": "doc-parent",
                            "chunk_index": 2,
                            "total_chunks": 3,
                            "cb_ids": ["cb-10"],
                        },
                    ),
                    _make_record(
                        "doc-101",
                        "Context===CR===Hello world ",
                        {
                            "data_source": "jenkins_docs",
                            "parent_id": "doc-parent",
                            "chunk_index": 1,
                            "total_chunks": 3,
                            "cb_ids": ["cb-10"],
                        },
                    ),
                ],
                None,
            )
        if call_num == 3:
            # Site 2 (code blocks)
            return (
                [
                    _make_record(
                        "cb-10-0",
                        "echo 'hi'",
                        {
                            "data_source": "code_blocks",
                            "parent_id": "cb-10",
                            "chunk_index": 0,
                            "cb_index": 0,
                        },
                    )
                ],
                None,
            )
        # Site 1 (parent for discourse_topics)
        return (
            [
                _make_record(
                    "topic-1",
                    "Reply two",
                    {
                        "data_source": "discourse_topics",
                        "parent_id": "topic-77",
                        "chunk_index": 1,
                        "total_chunks": 2,
                    },
                ),
                _make_record(
                    "topic-0",
                    "Question one",
                    {
                        "data_source": "discourse_topics",
                        "parent_id": "topic-77",
                        "chunk_index": 0,
                        "total_chunks": 2,
                    },
                ),
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "hybrid_retriever", fake_hybrid_retriever)
    monkeypatch.setattr(tools_mod, "get_with_metadata", fake_get_with_metadata)

    fetch_tool = _get_fetch_tool()
    output = await fetch_tool.ainvoke({"query": "pipeline syntax"})

    expected = (
        "These documents might be useful to answer user question:\n"
        "DOCUMENT 0:\n"
        "Hello world [[CODE_BLOCK_0]] end\n".replace("[[CODE_BLOCK_0]]", "echo 'hi'")
        + "DOCUMENT 1:\n"
        "Question one\nReply two\n"
    )
    assert output == expected

    # Verify parameter forwarding at all 3 sites
    assert len(recorded_calls) == 4
    # Site 3
    assert recorded_calls[0]["limit"] == 1
    assert isinstance(recorded_calls[0]["payload_filter"], models.Filter)
    assert isinstance(
        recorded_calls[0]["payload_filter"].must[0], models.HasIdCondition
    )
    assert recorded_calls[0]["payload_filter"].must[0].has_id == ["doc-101"]
    # Site 1 (window)
    assert "limit" not in recorded_calls[1]
    assert [c.key for c in recorded_calls[1]["payload_filter"].must] == [
        "metadata.parent_id",
        "metadata.chunk_index",
    ]
    # Site 2
    assert recorded_calls[2]["limit"] == 100
    assert recorded_calls[2]["payload_filter"].should is not None
    # Site 1 (parent)
    assert "limit" not in recorded_calls[3]
    assert [c.key for c in recorded_calls[3]["payload_filter"].must] == [
        "metadata.parent_id"
    ]


async def test_retrieve_chunk_context_direct_equivalence(monkeypatch):
    def fake_get_with_metadata(**kwargs):
        if kwargs.get("limit") == 100:
            return (
                [
                    _make_record(
                        "cb-0",
                        "node { sh 'make' }",
                        {
                            "parent_id": "cb-p",
                            "chunk_index": 0,
                            "cb_index": 1,
                        },
                    )
                ],
                None,
            )
        return (
            [
                _make_record(
                    "p-0",
                    "Ctx===CR===Run [[CODE_BLOCK_1]]",
                    {
                        "parent_id": "doc-p",
                        "chunk_index": 0,
                        "total_chunks": 1,
                        "data_source": "plugin_docs",
                        "cb_ids": ["cb-p"],
                    },
                )
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "get_with_metadata", fake_get_with_metadata)
    chunk = Document(
        id="p-0",
        page_content="Ctx===CR===Run [[CODE_BLOCK_1]]",
        metadata={
            "parent_id": "doc-p",
            "chunk_index": 0,
            "total_chunks": 1,
            "data_source": "plugin_docs",
        },
    )
    text, code_blocks = await retrieve_chunk_context(chunk, "window", useful_cb=None)
    assert text == "Run node { sh 'make' }"
    assert code_blocks == ["node { sh 'make' }"]


async def test_concurrent_multi_request_execution_without_cross_contamination(
    monkeypatch,
):
    monkeypatch.setattr(tools_mod, "ENABLE_RERANKING", False)
    num_requests = 5
    per_scroll_delay = 0.12

    lock = threading.Lock()
    in_flight = 0
    max_in_flight = 0

    async def fake_hybrid_retriever(query: str, payload_filter: models.Filter, k: int):
        req_id = query.split("-")[-1]
        return [
            Document(
                id=f"doc-{req_id}",
                page_content="seed",
                metadata={
                    "data_source": "jenkins_docs",
                    "parent_id": f"parent-{req_id}",
                    "chunk_index": 0,
                    "total_chunks": 1,
                },
            )
        ]

    def slow_get_with_metadata(
        payload_filter: models.Filter, limit: int = 10, offset: int = 0
    ):
        nonlocal in_flight, max_in_flight
        parent_val = payload_filter.must[0].match.value
        req_id = parent_val.split("-")[-1]

        with lock:
            in_flight += 1
            if in_flight > max_in_flight:
                max_in_flight = in_flight
        try:
            time.sleep(per_scroll_delay)
        finally:
            with lock:
                in_flight -= 1

        return (
            [
                _make_record(
                    f"rec-{req_id}",
                    f"unique-payload-for-{req_id}",
                    {
                        "data_source": "jenkins_docs",
                        "parent_id": parent_val,
                        "chunk_index": 0,
                        "total_chunks": 1,
                    },
                )
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "hybrid_retriever", fake_hybrid_retriever)
    monkeypatch.setattr(tools_mod, "get_with_metadata", slow_get_with_metadata)

    fetch_tool = _get_fetch_tool()
    start = time.perf_counter()
    results = await asyncio.gather(
        *[fetch_tool.ainvoke({"query": f"req-{i}"}) for i in range(num_requests)]
    )
    elapsed = time.perf_counter() - start

    assert max_in_flight >= 2
    assert elapsed < (num_requests * per_scroll_delay) * 0.85
    for i, res in enumerate(results):
        assert f"unique-payload-for-{i}" in res
        for j in range(num_requests):
            if j != i:
                assert f"unique-payload-for-{j}" not in res


@pytest.mark.parametrize("failing_site", ["site1", "site2", "site3"])
@pytest.mark.parametrize(
    ("exc_cls", "exc_msg"),
    [
        (RuntimeError, "qdrant scroll failed"),
        (TimeoutError, "qdrant scroll timed out"),
    ],
)
async def test_error_propagation_without_blocking(
    monkeypatch, failing_site: str, exc_cls: type[Exception], exc_msg: str
):
    monkeypatch.setattr(tools_mod, "ENABLE_RERANKING", False)
    started_event = threading.Event()
    release_event = threading.Event()

    async def fake_hybrid_retriever(query: str, payload_filter: models.Filter, k: int):
        return [
            Document(
                id="cb-hit",
                page_content="code",
                metadata={
                    "data_source": "code_blocks",
                    "parent_id": "cb-err",
                    "chunk_index": 0,
                    "related_id": "prose-err",
                },
            )
        ]

    def failing_get_with_metadata(
        payload_filter: models.Filter, limit: int = 10, offset: int = 0
    ):
        site = _classify_call(payload_filter, limit)
        if site == failing_site:
            started_event.set()
            assert release_event.wait(timeout=5.0), "release_event timed out"
            raise exc_cls(exc_msg)

        if site == "site3":
            return (
                [
                    _make_record(
                        "prose-err",
                        "Prose [[CODE_BLOCK_0]]",
                        {
                            "data_source": "jenkins_docs",
                            "parent_id": "doc-err",
                            "chunk_index": 0,
                            "total_chunks": 1,
                            "cb_ids": ["cb-err"],
                        },
                    )
                ],
                None,
            )
        return (
            [
                _make_record(
                    "prose-err",
                    "Prose [[CODE_BLOCK_0]]",
                    {
                        "data_source": "jenkins_docs",
                        "parent_id": "doc-err",
                        "chunk_index": 0,
                        "total_chunks": 1,
                        "cb_ids": ["cb-err"],
                    },
                )
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "hybrid_retriever", fake_hybrid_retriever)
    monkeypatch.setattr(tools_mod, "get_with_metadata", failing_get_with_metadata)

    fetch_tool = _get_fetch_tool()
    ticks_while_blocked = 0
    stop_heartbeat = asyncio.Event()

    async def heartbeat():
        nonlocal ticks_while_blocked
        while not stop_heartbeat.is_set():
            ticks_while_blocked += 1
            await asyncio.sleep(0.005)

    heartbeat_task = asyncio.create_task(heartbeat())
    fetch_task = asyncio.create_task(fetch_tool.ainvoke({"query": "trigger error"}))
    try:
        await _wait_until_set(started_event)
        before = ticks_while_blocked
        deadline = time.monotonic() + 2.0
        while ticks_while_blocked - before < 5:
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.005)
        assert ticks_while_blocked - before >= 5
        assert not fetch_task.done()
    finally:
        release_event.set()
        stop_heartbeat.set()
        await asyncio.gather(heartbeat_task, return_exceptions=True)

    with pytest.raises(exc_cls, match=exc_msg):
        await fetch_task


@pytest.mark.parametrize("cancel_at_site", ["site3", "site1"])
async def test_cancellation_surfaces_promptly_and_skips_subsequent_calls(
    monkeypatch, cancel_at_site: str
):
    monkeypatch.setattr(tools_mod, "ENABLE_RERANKING", False)
    started_event = threading.Event()
    release_event = threading.Event()
    invoked_sites: list[str] = []

    async def fake_hybrid_retriever(query: str, payload_filter: models.Filter, k: int):
        return [
            Document(
                id="cb-hit-0",
                page_content="code",
                metadata={
                    "data_source": "code_blocks",
                    "parent_id": "cb-cancel",
                    "chunk_index": 0,
                    "related_id": "prose-cancel-0",
                },
            ),
            Document(
                id="doc-hit-1",
                page_content="second doc",
                metadata={
                    "data_source": "jenkins_docs",
                    "parent_id": "doc-cancel-1",
                    "chunk_index": 0,
                    "total_chunks": 1,
                },
            ),
        ]

    def blocking_get_with_metadata(
        payload_filter: models.Filter, limit: int = 10, offset: int = 0
    ):
        site = _classify_call(payload_filter, limit)
        invoked_sites.append(site)
        if site == cancel_at_site:
            started_event.set()
            release_event.wait(timeout=5.0)
            return ([], None)

        return (
            [
                _make_record(
                    "prose-cancel-0",
                    "Prose [[CODE_BLOCK_0]]",
                    {
                        "data_source": "jenkins_docs",
                        "parent_id": "doc-cancel-0",
                        "chunk_index": 0,
                        "total_chunks": 1,
                        "cb_ids": ["cb-cancel"],
                    },
                )
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "hybrid_retriever", fake_hybrid_retriever)
    monkeypatch.setattr(tools_mod, "get_with_metadata", blocking_get_with_metadata)

    fetch_tool = _get_fetch_tool()
    fetch_task = asyncio.create_task(fetch_tool.ainvoke({"query": "cancel test"}))

    try:
        await _wait_until_set(started_event)
        cancel_start = time.perf_counter()
        fetch_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await fetch_task
        cancel_elapsed = time.perf_counter() - cancel_start

        assert cancel_elapsed < 0.5
        if cancel_at_site == "site3":
            assert invoked_sites == ["site3"]
        else:
            assert invoked_sites == ["site3", "site1"]
    finally:
        release_event.set()


async def test_edge_boundaries_empty_retrieval_missing_related_and_no_codeblocks(
    monkeypatch,
):
    monkeypatch.setattr(tools_mod, "ENABLE_RERANKING", False)
    calls: list[dict[str, Any]] = []

    def tracking_get_with_metadata(**kwargs):
        calls.append(kwargs)
        if kwargs.get("limit") == 1:
            return ([], None)
        return (
            [
                _make_record(
                    "plain-doc",
                    "Plain prose without code blocks",
                    {
                        "data_source": "jenkins_docs",
                        "parent_id": "plain-parent",
                        "chunk_index": 0,
                        "total_chunks": 1,
                    },
                )
            ],
            None,
        )

    monkeypatch.setattr(tools_mod, "get_with_metadata", tracking_get_with_metadata)
    fetch_tool = _get_fetch_tool()

    # 1. hybrid_retriever returns [] -> 0 scrolls
    async def empty_retriever(query: str, payload_filter: models.Filter, k: int):
        return []

    monkeypatch.setattr(tools_mod, "hybrid_retriever", empty_retriever)
    empty_output = await fetch_tool.ainvoke({"query": "nothing"})
    assert empty_output == "These documents might be useful to answer user question:\n"
    assert calls == []

    # 2. related_id returns ([], None) -> skips retrieve_chunk_context;
    #    second hit without cb_ids -> calls Site 1 only, skips Site 2 (limit=100)
    async def mixed_retriever(query: str, payload_filter: models.Filter, k: int):
        return [
            Document(
                id="orphan-cb",
                page_content="orphan",
                metadata={
                    "data_source": "code_blocks",
                    "parent_id": "cb-orphan",
                    "chunk_index": 0,
                    "related_id": "missing-prose-id",
                },
            ),
            Document(
                id="plain-doc",
                page_content="Plain prose without code blocks",
                metadata={
                    "data_source": "jenkins_docs",
                    "parent_id": "plain-parent",
                    "chunk_index": 0,
                    "total_chunks": 1,
                },
            ),
        ]

    monkeypatch.setattr(tools_mod, "hybrid_retriever", mixed_retriever)
    mixed_output = await fetch_tool.ainvoke({"query": "mixed"})
    assert mixed_output == (
        "These documents might be useful to answer user question:\n"
        "DOCUMENT 1:\n"
        "Plain prose without code blocks\n"
    )
    assert len(calls) == 2
    assert calls[0].get("limit") == 1
    assert "limit" not in calls[1]


def test_fetch_from_vectordb_preserves_read_only_metadata():
    fetch_tool = _get_fetch_tool()
    assert fetch_tool.metadata == {"read_only": True}
