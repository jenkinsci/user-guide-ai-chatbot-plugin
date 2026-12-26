import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import NAMESPACE_DNS, uuid5

import pytest
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from data.chunking import chunker as chunker_module
from data.chunking.chunker import (
    CHUNK_ID_TEMPLATE,
    bind_chunks_to_code_blocks,
    process_doc,
    process_doc_list,
    start_chunker,
)
from data.models import DataSource
from data.tools.common import read_json_file, write_json_file


def _write_code_block(
    code_blocks_dir: Path, doc_id: str, cb_index: int, code: str
) -> str:
    cb_id = f"CB_{doc_id}_N_{cb_index}"
    cb_doc = Document(
        page_content=code,
        metadata={"data_source": "jenkins_docs", "cb_index": cb_index},
        id=cb_id,
    )
    write_json_file(code_blocks_dir / f"{cb_id}.json", cb_doc.model_dump())
    return cb_id


def test_process_doc_metadata_and_deterministic_uuids():
    content = " ".join(f"tok{i:04d}" for i in range(130))  # > 500 chars
    doc = Document(
        page_content=content,
        metadata={"data_source": "jenkins_docs", "title": "Pipeline Guide"},
        id="J_DOC_PIPELINE",
    )
    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=100)

    chunks_first, ids_first = process_doc(doc, splitter)
    chunks_second, ids_second = process_doc(doc, splitter)

    assert len(chunks_first) >= 2
    assert ids_first == [
        CHUNK_ID_TEMPLATE.format("J_DOC_PIPELINE", i) for i in range(len(chunks_first))
    ]
    assert ids_first == ids_second
    assert [c.id for c in chunks_first] == [c.id for c in chunks_second]

    for idx, (chunk, raw_id) in enumerate(zip(chunks_first, ids_first)):
        assert chunk.id == str(uuid5(NAMESPACE_DNS, raw_id))
        assert chunk.metadata["chunk_index"] == idx
        assert chunk.metadata["total_chunks"] == len(chunks_first)
        assert chunk.metadata["parent_id"] == "J_DOC_PIPELINE"
        assert chunk.metadata["data_source"] == "jenkins_docs"
        assert chunk.metadata["title"] == "Pipeline Guide"


def test_process_doc_empty_content_returns_empty_lists():
    doc = Document(
        page_content="", metadata={"data_source": "jenkins_docs"}, id="EMPTY"
    )
    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=100)

    chunks, chunk_ids = process_doc(doc, splitter)

    assert chunks == []
    assert chunk_ids == []


@pytest.mark.parametrize(
    "source",
    [DataSource.JENKINS_DOCS.value, DataSource.PLUGIN_DOCS.value],
)
def test_process_doc_list_docs_sources_have_100_char_overlap(
    tmp_path: Path, source: str
):
    content = " ".join(f"w{i:04d}" for i in range(130))
    doc = Document(
        page_content=content, metadata={"data_source": source}, id="DOC_OVERLAP"
    )

    chunks, _ = process_doc_list([doc], source, tmp_path)

    assert len(chunks) >= 2
    overlap_tokens = set(chunks[0].page_content.split()) & set(
        chunks[1].page_content.split()
    )
    assert len(overlap_tokens) > 0
    # Overlap of 100 chars (~16 "w0000 " tokens) should preserve a long shared boundary
    shared_suffix_len = len(
        " ".join(chunks[0].page_content.split()[-len(overlap_tokens) :])
    )
    assert 50 <= shared_suffix_len <= 100
    assert chunks[0].page_content.endswith(
        " ".join(chunks[1].page_content.split()[: len(overlap_tokens)])
    )


@pytest.mark.parametrize(
    "source",
    [
        DataSource.DISCOURSE_TOPICS.value,
        DataSource.REDDIT_THREADS.value,
        "code_blocks",
    ],
)
def test_process_doc_list_thread_and_code_block_sources_have_zero_overlap(
    tmp_path: Path, source: str
):
    content = " ".join(f"u{i:04d}" for i in range(130))
    doc = Document(
        page_content=content, metadata={"data_source": source}, id="THREAD_1"
    )

    chunks, _ = process_doc_list([doc], source, tmp_path)

    assert len(chunks) >= 2
    first_tokens = set(chunks[0].page_content.split())
    second_tokens = set(chunks[1].page_content.split())
    assert first_tokens.isdisjoint(second_tokens)


def test_process_doc_list_skips_code_block_binding_for_code_blocks_source(
    tmp_path: Path,
):
    cb_dir = tmp_path / "code_blocks"
    cb_dir.mkdir()
    cb_id = _write_code_block(cb_dir, "CB_SRC", 0, "echo hi")

    # Even if a code_blocks document happens to contain placeholder syntax,
    # process_doc_list(..., source="code_blocks", ...) must not bind it.
    doc = Document(
        page_content="See [[CODE_BLOCK_0]]",
        metadata={"data_source": "code_blocks"},
        id="CB_SRC",
    )

    chunks, _ = process_doc_list([doc], "code_blocks", cb_dir)

    assert len(chunks) == 1
    assert "cb_ids" not in chunks[0].metadata
    cb_data = read_json_file(cb_dir / f"{cb_id}.json")
    assert "related_id" not in cb_data["metadata"]


def test_bind_chunks_to_code_blocks_binds_multiple_and_skips_unreferenced(
    tmp_path: Path,
):
    cb_dir = tmp_path / "code_blocks"
    cb_dir.mkdir()
    doc_id = "J_DOC_MULTI"
    cb0_id = _write_code_block(cb_dir, doc_id, 0, "pipeline { }")
    cb1_id = _write_code_block(cb_dir, doc_id, 1, "agent any")
    unrelated_id = _write_code_block(cb_dir, "OTHER_DOC", 0, "unrelated")
    # Non-matching filename and directory should be safely ignored
    (cb_dir / f"CB_{doc_id}_invalid.json").write_text("{}", encoding="utf-8")
    (cb_dir / f"CB_{doc_id}_dir.json").mkdir()

    chunks = [
        Document(
            page_content="First [[CODE_BLOCK_1]] and [[CODE_BLOCK_0]]",
            metadata={"chunk_index": 0},
            id="chunk-uuid-0",
        ),
        Document(
            page_content="Second chunk without placeholders",
            metadata={"chunk_index": 1},
            id="chunk-uuid-1",
        ),
    ]

    updated = bind_chunks_to_code_blocks(chunks, doc_id, cb_dir)

    assert updated[0].metadata["cb_ids"] == [cb0_id, cb1_id]
    assert "cb_ids" not in updated[1].metadata

    cb0_disk = read_json_file(cb_dir / f"{cb0_id}.json")
    cb1_disk = read_json_file(cb_dir / f"{cb1_id}.json")
    unrelated_disk = read_json_file(cb_dir / f"{unrelated_id}.json")

    assert cb0_disk["metadata"]["related_id"] == "chunk-uuid-0"
    assert cb1_disk["metadata"]["related_id"] == "chunk-uuid-0"
    assert "related_id" not in unrelated_disk["metadata"]


def test_bind_chunks_to_code_blocks_shared_placeholder_in_overlapping_chunks(
    tmp_path: Path,
):
    cb_dir = tmp_path / "code_blocks"
    cb_dir.mkdir()
    doc_id = "J_DOC_SHARED_CB"
    cb0_id = _write_code_block(cb_dir, doc_id, 0, "sh 'mvn test'")

    # Place [[CODE_BLOCK_0]] inside the ~100-char overlap window near char 450
    prefix_tokens = [f"p{i:03d}" for i in range(88)]  # ~440 chars
    suffix_tokens = [f"s{i:03d}" for i in range(40)]
    text = " ".join(prefix_tokens + ["[[CODE_BLOCK_0]]"] + suffix_tokens)

    doc = Document(
        page_content=text, metadata={"data_source": "jenkins_docs"}, id=doc_id
    )
    chunks, _ = process_doc_list([doc], DataSource.JENKINS_DOCS.value, cb_dir)

    assert len(chunks) >= 2
    assert "[[CODE_BLOCK_0]]" in chunks[0].page_content
    assert "[[CODE_BLOCK_0]]" in chunks[1].page_content
    assert chunks[0].metadata["cb_ids"] == [cb0_id]
    assert chunks[1].metadata["cb_ids"] == [cb0_id]

    # bind_chunks_to_code_blocks mutates the shared code_block document in place,
    # so related_id reflects the last matching chunk's id.
    cb0_disk = read_json_file(cb_dir / f"{cb0_id}.json")
    assert cb0_disk["metadata"]["related_id"] == chunks[1].id


def test_placeholder_split_across_500_char_boundary_does_not_bind(tmp_path: Path):
    cb_dir = tmp_path / "code_blocks"
    cb_dir.mkdir()
    doc_id = "THREAD_SPLIT"
    cb0_id = _write_code_block(cb_dir, doc_id, 0, "echo split")

    # No whitespace separators force a hard split at index 500 inside [[CODE_BLOCK_0]]
    text = ("a" * 494) + "[[CODE_BLOCK_0]]" + ("b" * 20)
    doc = Document(
        page_content=text, metadata={"data_source": "discourse_topics"}, id=doc_id
    )

    chunks, _ = process_doc_list([doc], DataSource.DISCOURSE_TOPICS.value, cb_dir)

    assert len(chunks) == 2
    assert chunks[0].page_content.endswith("[[CODE")
    assert chunks[1].page_content.startswith("_BLOCK_0]]")
    assert "cb_ids" not in chunks[0].metadata
    assert "cb_ids" not in chunks[1].metadata
    cb0_disk = read_json_file(cb_dir / f"{cb0_id}.json")
    assert "related_id" not in cb0_disk["metadata"]


@pytest.mark.asyncio
async def test_start_chunker_writes_chunks_and_respects_test_flag(
    tmp_path: Path, monkeypatch
):
    output_dir = tmp_path / "output"
    docs_dir = output_dir / "documents"
    cb_dir = docs_dir / "code_blocks"
    jenkins_dir = docs_dir / DataSource.JENKINS_DOCS.value
    plugin_dir = docs_dir / DataSource.PLUGIN_DOCS.value

    cb_dir.mkdir(parents=True)
    jenkins_dir.mkdir(parents=True)
    plugin_dir.mkdir(parents=True)  # Empty source directory should be skipped cleanly

    doc_id = "J_DOC_ASYNC"
    cb_id = _write_code_block(cb_dir, doc_id, 0, "echo hello")
    doc = Document(
        page_content="Use [[CODE_BLOCK_0]] in pipeline.",
        metadata={"data_source": DataSource.JENKINS_DOCS.value},
        id=doc_id,
    )
    write_json_file(jenkins_dir / f"{doc_id}.json", doc.model_dump())

    contextualize_spy = AsyncMock(side_effect=lambda chunks, out_dir, src: chunks)
    monkeypatch.setattr(chunker_module, "ENABLE_CONTEXTUAL_RETRIEVAL", True)
    monkeypatch.setattr(chunker_module, "contextualize_chunk_list", contextualize_spy)

    # When test=True, contextualize_chunk_list must NOT run even if enabled
    await start_chunker(
        [DataSource.JENKINS_DOCS, DataSource.PLUGIN_DOCS], output_dir, test=True
    )
    contextualize_spy.assert_not_awaited()

    chunk_file = (
        output_dir / "chunks" / DataSource.JENKINS_DOCS.value / f"{doc_id}_C_0.json"
    )
    cb_chunk_file = output_dir / "chunks" / "code_blocks" / f"{cb_id}_C_0.json"
    assert chunk_file.exists()
    assert cb_chunk_file.exists()

    chunk_payload = json.loads(chunk_file.read_text(encoding="utf-8"))
    assert chunk_payload["metadata"]["cb_ids"] == [cb_id]
    assert chunk_payload["metadata"]["parent_id"] == doc_id

    # When test=False and contextual retrieval enabled, contextualize_chunk_list runs
    await start_chunker([DataSource.JENKINS_DOCS], output_dir, test=False)
    assert contextualize_spy.await_count == 2  # jenkins_docs + code_blocks
