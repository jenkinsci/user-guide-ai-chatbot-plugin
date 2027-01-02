from langchain_core.documents import Document
from qdrant_client.conversions.common_types import Record
from difflib import SequenceMatcher
from typing import List, Dict, Any
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from urllib.parse import quote
import re

CONTEXT_CHUNK_SEPARATOR = "===CR==="
CODE_BLOCK_PLACEHOLDER_PATTERN = r"\[\[CODE_BLOCK_(\d+)\]\]"

MAX_QUOTE_WORDS = 12


def format_tools_for_prompt(tools: list[BaseTool]) -> str:
    """
    Iterates over a list of BaseTool objects and generates a formatted string.
    Extracts custom instructions directly from the tool's description if 'HINT:' is present.
    """
    formatted_list = []

    for tool in tools:
        tool_name = tool.name
        tool_args = tool.args

        keys = (
            [k for k in tool_args.keys() if k not in ["run_manager", "callbacks"]]
            if tool_args
            else []
        )

        if keys:
            formatted_keys = ", ".join([f'"{k}"' for k in keys])
            args_str = f"REQUIRED args: {formatted_keys}"
        else:
            args_str = "args: NONE"

        tool_string = f"- {tool_name} ({args_str})"

        # Parse the docstring (description) for the 'HINT:' keyword
        description = tool.description
        if "HINT:" in description:
            # Split the string at 'HINT:' and take everything after it
            extracted_hint = description.split("HINT:")[1].strip()

            # In case there are multiple lines after the hint, extract only the first line
            single_line_hint = extracted_hint.split("\n")[0].strip()

            tool_string += f" -> {single_line_hint}"

        formatted_list.append(tool_string)

    # Join the elements with double newlines for clear spacing
    return "\n\n".join(formatted_list)


def qdrant_record_to_langchain_doc(records: list[Record]) -> list[Document]:
    """
    Converts a Qdrant record list in a Langchain Document list.
    """
    docs = []

    for r in records:
        payload = r.payload or {}

        page_content = payload.pop("page_content", "")

        metadata = {**payload.get("metadata", {})}

        docs.append(Document(id=r.id, page_content=page_content, metadata=metadata))

    return docs


def get_quote(text: str) -> str | None:
    """
    Returns a few words of a chunk that stand next to each other on the page too.
    Each line of a chunk is one piece of text on the page, so take the longest one.
    """
    text = text.split(CONTEXT_CHUNK_SEPARATOR, 1)[-1]
    lines = re.sub(CODE_BLOCK_PLACEHOLDER_PATTERN, "\n", text).splitlines()
    words = max((line.split() for line in lines), key=len, default=[])
    return " ".join(words[:MAX_QUOTE_WORDS]) if len(words) >= 3 else None


def get_document_source(chunk: Document) -> dict[str, str | None] | None:
    """
    Returns the title, link, and kind of the page a chunk was taken from, plus a
    quote that marks the place on docs pages. The quote is None when the link
    opens the plain page or already points to the right place.
    """
    page = chunk.metadata
    title = page.get("title")
    quote_on_page = None

    if isinstance(page.get("plugin_name"), str) and page["plugin_name"].strip():
        title = page["plugin_name"].strip()
        url = f"https://plugins.jenkins.io/{title}/"
        kind = "plugin"
    elif isinstance(page.get("path"), str) and page["path"].strip("/"):
        path = page["path"].lstrip("/")
        url = f"https://www.jenkins.io/{path}"
        quote_on_page = get_quote(chunk.page_content)
        kind = "docs"
        if not title or title == "Untitled":
            title = path.strip("/")
    elif (
        isinstance(page.get("post_id"), str)
        and page["post_id"]
        and isinstance(page.get("reply_id"), str)
        and page["reply_id"]
    ):
        # Reddit ids have a type in front, e.g. t3_ for a post
        post, reply = (page[key].split("_")[-1] for key in ("post_id", "reply_id"))
        url = f"https://www.reddit.com/comments/{post}/_/{reply}/"
        kind = "reddit"
    elif (
        isinstance(page.get("url"), str)
        and page["url"].startswith("/")
        and not page["url"].startswith("//")
    ):
        url = f"https://community.jenkins.io{page['url']}"
        kind = "forum"
    else:
        return None

    return {"title": title or url, "url": url, "kind": kind, "quote": quote_on_page}


def get_answer_sources(messages: list[BaseMessage]) -> list[dict[str, str]]:
    """
    Returns the title, link, and kind of each page the searches for the last
    question found. Pass the messages the model is given, so that a search
    result that no longer fits in the prompt is not listed.
    """
    last_question = max(
        (i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1
    )
    quotes: dict[tuple[str, str, str | None], list[str]] = {}

    for message in messages[last_question + 1 :]:
        if isinstance(message, ToolMessage):
            for source in message.artifact or []:
                page = (source["title"], source["url"], source.get("kind"))
                page_quotes = quotes.setdefault(page, [])
                if source.get("quote") and source["quote"] not in page_quotes:
                    page_quotes.append(source["quote"])

    sources = []
    for (title, url, kind), page_quotes in quotes.items():
        # A text fragment makes the browser scroll to the quotes and highlight them.
        # Without a match the page just opens at the top.
        fragment = "&".join(
            "text=" + quote(q, safe="").replace("-", "%2D") for q in page_quotes
        )
        entry = {"title": title, "url": url + (f"#:~:{fragment}" if fragment else "")}
        if kind:
            entry["kind"] = kind
        sources.append(entry)
    return sources


def remove_chunk_overlap(chunks: list[str]) -> str:
    """Join a chunk list removing the duplicated parts at the ends."""
    if not chunks:
        return ""

    reconstructed_text = chunks[0]

    for i in range(1, len(chunks)):
        next_chunk = chunks[i]

        max_overlap_search = min(len(reconstructed_text), len(next_chunk))

        match = SequenceMatcher(
            None,
            reconstructed_text[-max_overlap_search:],
            next_chunk[:max_overlap_search],
        ).find_longest_match(0, max_overlap_search, 0, max_overlap_search)

        if match.b == 0 and (match.a + match.size) == max_overlap_search:
            reconstructed_text += next_chunk[match.size :]
        else:
            reconstructed_text += next_chunk

    return reconstructed_text


def remove_chunk_context(chunks: list[Document]) -> list[Document]:
    """Remove context from each chunks (Contextual Retrieval)"""

    for c in chunks:
        c.page_content = c.page_content.split(CONTEXT_CHUNK_SEPARATOR, 1)[-1]

    return chunks


def format_workspace_tree(workspaces: List[Dict[str, Any]]) -> str:
    """
    Formats the JSON workspace payload into a compact, token-efficient list of flat paths.
    This provides the LLM with the exact strings needed for the 'filePath' parameter,
    eliminating hallucinations and path reconstruction errors.

    Args:
        workspaces: The parsed JSON list returned by the Jenkins API.

    Returns:
        A formatted string easily digestible by the LLM.
    """
    if not workspaces or not isinstance(workspaces, list):
        return "No workspace data found."

    output_lines = []

    for ws in workspaces:
        ws_id = ws.get("workspaceId", "unknown-id")
        node_name = ws.get("node", "unknown-node")

        output_lines.append(f"=== Workspace ID: {ws_id} (Node: {node_name}) ===")

        tree_root = ws.get("tree", {})
        if not tree_root:
            output_lines.append("  [Empty workspace]\n")
            continue

        # Helper recursive function to extract flat relative paths
        def extract_paths(
            node_dict: Dict[str, Any], current_path: str = ""
        ) -> List[str]:
            paths = []
            children = node_dict.get("children", [])

            for child in children:
                child_name = child.get("name", "")
                child_type = child.get("type", "file")

                # Build the relative path (e.g., "src/main" + "/" + "App.java")
                new_path = (
                    f"{current_path}/{child_name}" if current_path else child_name
                )

                if child_type == "directory":
                    # Recursively extract paths from subdirectories
                    paths.extend(extract_paths(child, new_path))
                else:
                    # It's a file, add the exact path to the list
                    paths.append(new_path)

            return paths

        # Extract and sort paths alphabetically for better LLM readability
        file_paths = extract_paths(tree_root)
        if file_paths:
            for fp in sorted(file_paths):
                output_lines.append(f"- {fp}")
        else:
            output_lines.append("  [No files found]")

        output_lines.append("")

    return "\n".join(output_lines).strip()
