from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest
from langchain_core.documents import Document
from qdrant_client.models import Record

from agent.tools import tools
from data.chunking.chunker import process_doc_list
from data.formatting.jenkins_docs_formatter import process_page


def _record(record_id, page_content, metadata):
    return Record(
        id=record_id,
        payload={"page_content": page_content, "metadata": dict(metadata)},
    )


@pytest.mark.asyncio
async def test_retrieve_chunk_context_restores_code_block_indentation(monkeypatch):
    code = "jenkins:\n  # " + "a" * 470 + "\n  numExecutors: 2"
    split_at = code.index("numExecutors: 2")
    prefix, last_line = code[:split_at], code[split_at:]

    page = _record(
        1,
        "Deploy\n[[CODE_BLOCK_0]]",
        {
            "parent_id": "J_DOC",
            "data_source": "jenkins_docs",
            "chunk_index": 0,
            "total_chunks": 1,
            "cb_ids": ["CB_J_DOC_N_0"],
        },
    )
    cb_first = _record(
        2,
        prefix.strip(),
        {"parent_id": "CB_J_DOC_N_0", "chunk_index": 0, "cb_index": 0},
    )
    cb_second = _record(
        3,
        last_line.strip(),
        {
            "parent_id": "CB_J_DOC_N_0",
            "chunk_index": 1,
            "cb_index": 0,
            "separator_before": "\n  ",
        },
    )
    hit = Document(
        page_content=page.payload["page_content"], metadata=page.payload["metadata"]
    )
    monkeypatch.setattr(
        tools,
        "get_with_metadata",
        Mock(side_effect=[([page], None), ([cb_first, cb_second], None)]),
    )

    text, blocks = await tools.retrieve_chunk_context(hit, "window", None)

    assert blocks == [code]
    assert text.splitlines()[-1] == "  numExecutors: 2"


@pytest.mark.asyncio
async def test_retrieve_chunk_context_uses_empty_separator_when_present(monkeypatch):
    code = "print('" + "z" * 650 + "')"
    page = _record(
        1,
        "Run this\n[[CODE_BLOCK_0]]",
        {
            "parent_id": "J_DOC",
            "data_source": "jenkins_docs",
            "chunk_index": 0,
            "total_chunks": 1,
            "cb_ids": ["CB_J_DOC_N_0"],
        },
    )
    cb_first = _record(
        2,
        code[:500],
        {"parent_id": "CB_J_DOC_N_0", "chunk_index": 0, "cb_index": 0},
    )
    cb_second = _record(
        3,
        code[500:],
        {
            "parent_id": "CB_J_DOC_N_0",
            "chunk_index": 1,
            "cb_index": 0,
            "separator_before": "",
        },
    )
    hit = Document(
        page_content=page.payload["page_content"], metadata=page.payload["metadata"]
    )
    monkeypatch.setattr(
        tools,
        "get_with_metadata",
        Mock(side_effect=[([page], None), ([cb_first, cb_second], None)]),
    )

    text, blocks = await tools.retrieve_chunk_context(hit, "window", None)

    assert blocks == [code]
    assert text == "Run this\n" + code


@pytest.mark.asyncio
async def test_retrieve_chunk_context_uses_newline_fallback_for_old_indexes(
    monkeypatch,
):
    page = _record(
        1,
        "Deploy\n[[CODE_BLOCK_0]]",
        {
            "parent_id": "J_DOC",
            "data_source": "jenkins_docs",
            "chunk_index": 0,
            "total_chunks": 1,
            "cb_ids": ["CB_J_DOC_N_0"],
        },
    )
    cb_first = _record(
        2,
        "first line",
        {"parent_id": "CB_J_DOC_N_0", "chunk_index": 0, "cb_index": 0},
    )
    cb_second = _record(
        3,
        "second line",
        {"parent_id": "CB_J_DOC_N_0", "chunk_index": 1, "cb_index": 0},
    )
    hit = Document(
        page_content=page.payload["page_content"], metadata=page.payload["metadata"]
    )
    monkeypatch.setattr(
        tools,
        "get_with_metadata",
        Mock(side_effect=[([page], None), ([cb_first, cb_second], None)]),
    )

    text, blocks = await tools.retrieve_chunk_context(hit, "window", None)

    assert blocks == ["first line\nsecond line"]
    assert text == "Deploy\nfirst line\nsecond line"


@pytest.mark.asyncio
async def test_retrieve_chunk_context_restores_indentation_for_partial_window(
    monkeypatch,
):
    code = "\n".join(f"    echo '{i}-" + "x" * 280 + "'" for i in range(8)).strip()
    _, blocks = process_page("/doc/pipeline/", f"<pre>{code}</pre>", {})
    with TemporaryDirectory() as tmp:
        chunks, _ = process_doc_list(blocks, "code_blocks", Path(tmp))

    # A direct hit on chunk 6 returns the window of chunks 4-7.
    window = chunks[4:8]
    page = _record(
        1,
        "Run this\n[[CODE_BLOCK_0]]",
        {
            "parent_id": "J_DOC",
            "data_source": "jenkins_docs",
            "chunk_index": 0,
            "total_chunks": 1,
            "cb_ids": ["CB_J_DOC_N_0"],
        },
    )
    cb_records = [
        _record(i + 2, chunk.page_content, chunk.metadata)
        for i, chunk in enumerate(window)
    ]
    hit = Document(
        page_content=page.payload["page_content"], metadata=page.payload["metadata"]
    )
    queries = []

    def fake_get_with_metadata(payload_filter=None, limit=None):
        queries.append((payload_filter, limit))
        return ([page], None) if len(queries) == 1 else (cb_records, None)

    monkeypatch.setattr(tools, "get_with_metadata", fake_get_with_metadata)

    text, returned_blocks = await tools.retrieve_chunk_context(
        hit, "window", ("CB_J_DOC_N_0", 6)
    )

    # A direct hit on chunk 6 requests the surrounding window 4-8.
    direct_filter = queries[1][0].should[0]
    assert direct_filter.must[0].match.value == "CB_J_DOC_N_0"
    assert (
        direct_filter.must[1].range.gte,
        direct_filter.must[1].range.lte,
    ) == (4, 8)

    assert returned_blocks[0].splitlines()[0].startswith("    echo '4-")
    assert all(line.startswith("    ") for line in returned_blocks[0].splitlines())
    assert text.startswith("Run this\n    echo '4-")
