from pathlib import Path
from tempfile import TemporaryDirectory

from langchain_core.documents import Document

from data.chunking.chunker import find_chunk_separators, process_doc_list
from data.formatting.jenkins_docs_formatter import process_page


def test_find_chunk_separators_recovers_newline_and_indentation():
    content = "jenkins:\n  numExecutors: 2\n\n  executors: 3"
    fragments = ["jenkins:", "numExecutors: 2", "executors: 3"]

    assert find_chunk_separators(content, fragments) == ["\n  ", "\n\n  "]


def test_split_code_blocks_keep_indentation_when_rejoined():
    for comment_length in (469, 470, 471, 472):
        code = "jenkins:\n  # " + "a" * comment_length + "\n  numExecutors: 2"
        _, blocks = process_page("/doc/pipeline/", f"<pre>{code}</pre>", {})
        assert blocks[0].page_content == code

        with TemporaryDirectory() as tmp:
            chunks, _ = process_doc_list(blocks, "code_blocks", Path(tmp))

        # This mirrors how retrieve_chunk_context joins ordered code block chunks.
        joined = chunks[0].page_content + "".join(
            chunk.metadata.get("separator_before", "\n") + chunk.page_content
            for chunk in chunks[1:]
        )
        assert joined == code
        assert joined.splitlines()[-1] == "  numExecutors: 2"


def test_split_code_blocks_without_gap_store_empty_separator():
    code = "print('" + "z" * 650 + "')"
    _, blocks = process_page("/doc/pipeline/", f"<pre>{code}</pre>", {})
    assert blocks[0].page_content == code

    with TemporaryDirectory() as tmp:
        chunks, _ = process_doc_list(blocks, "code_blocks", Path(tmp))

    assert [len(chunk.page_content) for chunk in chunks] == [500, 159]
    assert chunks[1].metadata["separator_before"] == ""

    joined = chunks[0].page_content + "".join(
        chunk.metadata.get("separator_before", "\n") + chunk.page_content
        for chunk in chunks[1:]
    )
    assert joined == code


def test_overlapping_prose_chunks_do_not_store_separators():
    prose = (
        "Jenkins pipeline documentation paragraph with useful details. " * 80
    ).strip()
    doc = Document(
        page_content=prose,
        metadata={"parent_id": "J_DOC", "data_source": "jenkins_docs"},
        id="J_DOC",
    )

    with TemporaryDirectory() as tmp:
        chunks, _ = process_doc_list([doc], "jenkins_docs", Path(tmp))

    assert len(chunks) > 1
    assert all("separator_before" not in chunk.metadata for chunk in chunks)
