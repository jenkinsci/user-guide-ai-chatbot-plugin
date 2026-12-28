from unittest.mock import Mock

import pytest
from langchain_core.documents import Document
from qdrant_client.models import Record

from agent.tools import tools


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
