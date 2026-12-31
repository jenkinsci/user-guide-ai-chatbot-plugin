import pytest
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from data.chunking.chunker import (
    bind_chunks_to_code_blocks,
    process_doc,
    process_doc_list,
)
from data.tools.common import read_json_file, write_json_file

AGENT_PAGE_ID = "J_AGENT_PAGE"
SHELL_SNIPPET_ID = f"CB_{AGENT_PAGE_ID}_N_0"


@pytest.fixture
def snippet_folder(tmp_path):
    """Folder holding one code block file, as the formatting phase saves it."""
    write_json_file(
        tmp_path / f"{SHELL_SNIPPET_ID}.json",
        {"page_content": "echo hello", "metadata": {}, "id": SHELL_SNIPPET_ID},
    )
    return tmp_path


def chunk_linked_from_snippet(snippet_folder):
    saved_snippet = read_json_file(snippet_folder / f"{SHELL_SNIPPET_ID}.json")
    return saved_snippet["metadata"].get("related_id")


def test_process_doc_metadata():
    """Each chunk knows its position and its parent, and keeps the document metadata."""
    agent_page = Document(
        page_content="a" * 1130, metadata={"title": "Agents"}, id=AGENT_PAGE_ID
    )
    page_cutter = RecursiveCharacterTextSplitter(chunk_size=450, chunk_overlap=0)

    page_slices, slice_names = process_doc(agent_page, page_cutter)

    assert slice_names == [f"{AGENT_PAGE_ID}_C_{slice_spot}" for slice_spot in range(3)]
    assert [page_slice.metadata for page_slice in page_slices] == [
        {
            "title": "Agents",
            "chunk_index": slice_spot,
            "total_chunks": 3,
            "parent_id": AGENT_PAGE_ID,
        }
        for slice_spot in range(3)
    ]


def test_process_doc_same_uuids_on_every_run():
    """Same document twice → same UUIDs, one per chunk."""
    agent_page = Document(page_content="a" * 1130, id=AGENT_PAGE_ID)
    page_cutter = RecursiveCharacterTextSplitter(chunk_size=450, chunk_overlap=0)

    monday_uuids = [
        page_slice.id for page_slice in process_doc(agent_page, page_cutter)[0]
    ]
    friday_uuids = [
        page_slice.id for page_slice in process_doc(agent_page, page_cutter)[0]
    ]

    assert monday_uuids == friday_uuids
    assert len(set(monday_uuids)) == 3


@pytest.mark.parametrize(
    "feed, slice_sizes",
    [
        ("jenkins_docs", [500, 330]),
        ("plugin_docs", [500, 330]),
        ("discourse_topics", [500, 230]),
        ("reddit_threads", [500, 230]),
    ],
)
def test_process_doc_list_overlap(tmp_path, feed, slice_sizes):
    agent_page = Document(page_content="a" * 730, id=AGENT_PAGE_ID)

    page_slices, _ = process_doc_list([agent_page], feed, tmp_path)

    assert [len(page_slice.page_content) for page_slice in page_slices] == slice_sizes


def test_bind_chunks_to_code_blocks(snippet_folder):
    """Only the chunk with the placeholder is linked to the code block, both ways."""
    install_step = Document(page_content="Run [[CODE_BLOCK_0]] first.", id="install")
    restart_step = Document(page_content="Then restart Jenkins.", id="restart")

    bind_chunks_to_code_blocks(
        [install_step, restart_step], AGENT_PAGE_ID, snippet_folder
    )

    assert install_step.metadata["cb_ids"] == [SHELL_SNIPPET_ID]
    assert "cb_ids" not in restart_step.metadata
    assert chunk_linked_from_snippet(snippet_folder) == "install"


def test_placeholder_in_two_overlapping_chunks(snippet_folder):
    """Both chunks point to the code block, which points back to the last one."""
    agent_page = Document(
        page_content="a" * 437 + "[[CODE_BLOCK_0]]" + "b" * 270, id=AGENT_PAGE_ID
    )

    page_slices, _ = process_doc_list([agent_page], "jenkins_docs", snippet_folder)

    earlier_slice, later_slice = page_slices
    assert earlier_slice.metadata["cb_ids"] == [SHELL_SNIPPET_ID]
    assert later_slice.metadata["cb_ids"] == [SHELL_SNIPPET_ID]
    assert chunk_linked_from_snippet(snippet_folder) == later_slice.id


@pytest.mark.parametrize(
    "feed, snippets_per_slice",
    [
        ("jenkins_docs", [None, [SHELL_SNIPPET_ID]]),
        ("discourse_topics", [None, None]),
    ],
)
def test_placeholder_cut_at_chunk_boundary(snippet_folder, feed, snippets_per_slice):
    agent_page = Document(
        page_content="a" * 485 + "[[CODE_BLOCK_0]]" + "b" * 85, id=AGENT_PAGE_ID
    )

    page_slices, _ = process_doc_list([agent_page], feed, snippet_folder)

    assert [
        page_slice.metadata.get("cb_ids") for page_slice in page_slices
    ] == snippets_per_slice
