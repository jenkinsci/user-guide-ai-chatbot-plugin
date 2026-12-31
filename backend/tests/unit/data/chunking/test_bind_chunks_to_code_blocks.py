from pathlib import Path

import pytest
from langchain_core.documents import Document

from data.chunking.chunker import PLACEHOLDER_TEMPLATE, bind_chunks_to_code_blocks
from data.tools.common import read_json_file, write_json_file

# Two documents whose ids share a prefix, as the formatting phase produces them:
# the Jenkins docs tree is hierarchical, so "J_-DOC-BOOK" is a prefix of
# "J_-DOC-BOOK-INSTALLING".
BOOK_PAGE_ID = "J_-DOC-BOOK"
INSTALL_PAGE_ID = "J_-DOC-BOOK-INSTALLING"


def code_block_file_name(doc_id: str, index: int) -> str:
    return f"CB_{doc_id}_N_{index}.json"


def save_code_block(folder, doc_id: str, index: int, snippet: str) -> str:
    """Saves one code block the way the formatting phase saves it."""
    code_block_id = f"CB_{doc_id}_N_{index}"
    write_json_file(
        folder / f"{code_block_id}.json",
        {
            "page_content": snippet,
            "metadata": {"parent_id": doc_id, "cb_index": index},
            "id": code_block_id,
        },
    )
    return code_block_id


def related_id_of(folder, doc_id: str, index: int):
    saved = read_json_file(folder / code_block_file_name(doc_id, index))
    return saved["metadata"].get("related_id")


def chunk_of(doc_id: str, *placeholder_indices: int) -> Document:
    placeholders = " ".join(
        PLACEHOLDER_TEMPLATE.format(index) for index in placeholder_indices
    )
    return Document(
        page_content=f"Run the following: {placeholders}",
        metadata={"parent_id": doc_id},
        id=f"chunk-of-{doc_id}",
    )


@pytest.fixture(params=["a_to_z", "z_to_a"])
def directory_order(request, monkeypatch):
    """Lists the code block folder in both directions.

    Which file wins a collision depends on the order the filesystem returns the
    folder in, so a test that only ever sees one order can pass against an
    implementation that matches on a prefix. Every test below that involves two
    documents runs under both orders.
    """
    unpatched_glob = Path.glob

    def ordered_glob(self, pattern, *args, **kwargs):
        return iter(
            sorted(
                unpatched_glob(self, pattern, *args, **kwargs),
                key=lambda path: path.name,
                reverse=request.param == "z_to_a",
            )
        )

    monkeypatch.setattr(Path, "glob", ordered_glob)
    return request.param


@pytest.fixture
def code_blocks_dir(tmp_path):
    """Two sibling pages, the longer id owning a code block the shorter one lacks."""
    save_code_block(tmp_path, BOOK_PAGE_ID, 0, "java -jar jenkins.war")
    save_code_block(tmp_path, INSTALL_PAGE_ID, 0, "brew install jenkins-lts")
    save_code_block(tmp_path, INSTALL_PAGE_ID, 1, "docker run jenkins/jenkins:lts")
    return tmp_path


def test_binds_only_the_documents_own_code_blocks(code_blocks_dir, directory_order):
    """A placeholder index the document has no code block for binds nothing."""
    chunk = chunk_of(BOOK_PAGE_ID, 1)

    bound_chunks = bind_chunks_to_code_blocks([chunk], BOOK_PAGE_ID, code_blocks_dir)

    assert "cb_ids" not in bound_chunks[0].metadata
    assert related_id_of(code_blocks_dir, INSTALL_PAGE_ID, 1) is None


def test_prefixed_sibling_does_not_shadow_the_documents_code_block(
    code_blocks_dir, directory_order
):
    """Index 0 resolves to this document's snippet, not to the sibling's."""
    chunk = chunk_of(BOOK_PAGE_ID, 0)

    bound_chunks = bind_chunks_to_code_blocks([chunk], BOOK_PAGE_ID, code_blocks_dir)

    assert bound_chunks[0].metadata["cb_ids"] == [f"CB_{BOOK_PAGE_ID}_N_0"]
    assert related_id_of(code_blocks_dir, BOOK_PAGE_ID, 0) == chunk.id
    assert related_id_of(code_blocks_dir, INSTALL_PAGE_ID, 0) is None


def test_longer_id_still_binds_its_own_code_blocks(code_blocks_dir, directory_order):
    """The document with the longer id is unaffected by the stricter match."""
    chunk = chunk_of(INSTALL_PAGE_ID, 0, 1)

    bound_chunks = bind_chunks_to_code_blocks([chunk], INSTALL_PAGE_ID, code_blocks_dir)

    assert bound_chunks[0].metadata["cb_ids"] == [
        f"CB_{INSTALL_PAGE_ID}_N_0",
        f"CB_{INSTALL_PAGE_ID}_N_1",
    ]
    assert related_id_of(code_blocks_dir, INSTALL_PAGE_ID, 0) == chunk.id
    assert related_id_of(code_blocks_dir, INSTALL_PAGE_ID, 1) == chunk.id
    assert related_id_of(code_blocks_dir, BOOK_PAGE_ID, 0) is None


def test_unrelated_file_names_are_ignored(tmp_path):
    """Files that do not follow "CB_{document_id}_N_{index}.json" are skipped."""
    save_code_block(tmp_path, BOOK_PAGE_ID, 0, "java -jar jenkins.war")
    write_json_file(
        tmp_path / f"CB_{BOOK_PAGE_ID}_N_notanindex.json",
        {"page_content": "ignored", "metadata": {}, "id": "ignored"},
    )

    chunk = chunk_of(BOOK_PAGE_ID, 0)

    bound_chunks = bind_chunks_to_code_blocks([chunk], BOOK_PAGE_ID, tmp_path)

    assert bound_chunks[0].metadata["cb_ids"] == [f"CB_{BOOK_PAGE_ID}_N_0"]


def test_glob_metacharacter_in_document_id_binds_its_code_block(tmp_path):
    """A "[" in the id is matched literally, not read as a glob character class."""
    bracketed_id = "J_-DOC-BOOK-[V1]"
    save_code_block(tmp_path, bracketed_id, 0, "java -jar jenkins.war")

    chunk = chunk_of(bracketed_id, 0)

    bound_chunks = bind_chunks_to_code_blocks([chunk], bracketed_id, tmp_path)

    assert bound_chunks[0].metadata["cb_ids"] == [f"CB_{bracketed_id}_N_0"]
    assert related_id_of(tmp_path, bracketed_id, 0) == chunk.id
