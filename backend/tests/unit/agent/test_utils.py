import pytest
from langchain_core.documents import Document
from langchain_core.tools import tool
from qdrant_client.conversions.common_types import Record
from agent.utils import (
    qdrant_record_to_langchain_doc,
    format_tools_for_prompt,
    remove_chunk_context,
    format_workspace_tree,
    remove_chunk_overlap,
)


@pytest.mark.parametrize(
    "chunks, expected",
    [
        ([], ""),
        (["Install Jenkins."], "Install Jenkins."),
        (["Install Jenkins.", "Run a build."], "Install Jenkins.Run a build."),
    ],
)
def test_remove_chunk_overlap(chunks, expected):
    assert remove_chunk_overlap(chunks) == expected


@pytest.mark.parametrize(
    "page_content, expected",
    [
        ("[CONTEXT]: About agents.===CR===Agents run builds.", "Agents run builds."),
        ("Agents run builds.", "Agents run builds."),
        ("[CONTEXT]: About agents.===CR===a===CR===b", "a===CR===b"),
    ],
)
def test_remove_chunk_context(page_content, expected):
    result = remove_chunk_context([Document(page_content=page_content)])
    assert [c.page_content for c in result] == [expected]


def test_qdrant_record_to_langchain_doc():
    record = Record(
        id="4",
        payload={"page_content": "Agents run builds.", "metadata": {"chunk_index": 0}},
    )

    result = qdrant_record_to_langchain_doc([record])

    assert len(result) == 1
    assert result[0].id == "4"
    assert result[0].page_content == "Agents run builds."
    assert result[0].metadata == {"chunk_index": 0}


def test_qdrant_record_to_langchain_doc_without_payload():
    """Record with no payload → empty text and metadata."""
    result = qdrant_record_to_langchain_doc([Record(id="4", payload=None)])

    assert result[0].page_content == ""
    assert result[0].metadata == {}


def test_format_workspace_tree():
    """Nested folders → flat file paths in alphabetical order."""
    workspaces = [
        {
            "workspaceId": "ws-1",
            "node": "built-in",
            "tree": {
                "children": [
                    {
                        "name": "src",
                        "type": "directory",
                        "children": [
                            {
                                "name": "main",
                                "type": "directory",
                                "children": [{"name": "App.java", "type": "file"}],
                            }
                        ],
                    },
                    {"name": "Jenkinsfile", "type": "file"},
                ]
            },
        }
    ]

    assert format_workspace_tree(workspaces) == (
        "=== Workspace ID: ws-1 (Node: built-in) ===\n"
        "- Jenkinsfile\n"
        "- src/main/App.java"
    )


@pytest.mark.parametrize(
    "tree, expected_message",
    [
        ({}, "[Empty workspace]"),
        ({"name": "job", "type": "directory", "children": []}, "[No files found]"),
    ],
)
def test_format_workspace_tree_empty_workspace(tree, expected_message):
    workspaces = [{"workspaceId": "ws-1", "node": "built-in", "tree": tree}]

    assert format_workspace_tree(workspaces) == (
        f"=== Workspace ID: ws-1 (Node: built-in) ===\n  {expected_message}"
    )


@pytest.mark.parametrize("workspaces", [None, [], "not a list"])
def test_format_workspace_tree_bad_input(workspaces):
    assert format_workspace_tree(workspaces) == "No workspace data found."


def test_format_tools_for_prompt():
    @tool
    def get_version() -> str:
        """Get the Jenkins version."""
        return ""

    @tool
    def read_build_log(job_name: str, build_number: int) -> str:
        """Read a build log.
        HINT: Use the latest build.
        This line is not part of the hint."""
        return ""

    assert format_tools_for_prompt([get_version, read_build_log]) == (
        "- get_version (args: NONE)\n\n"
        '- read_build_log (REQUIRED args: "job_name", "build_number") -> Use the latest build.'
    )
