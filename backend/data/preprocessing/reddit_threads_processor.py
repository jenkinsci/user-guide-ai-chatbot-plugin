from ..tools.common import read_json_file, write_json_file
from pathlib import Path
import os


def _iter_comments(
    comments: list[dict], seen_ids: set[str], visited_nodes: set[int] | None = None
):
    """Yield comments across the entire reply tree without revisiting nodes or IDs."""
    if visited_nodes is None:
        visited_nodes = set()

    for comment in comments:
        node_key = id(comment)
        if node_key in visited_nodes:
            continue
        visited_nodes.add(node_key)

        comment_id = comment.get("id")
        if comment_id and comment_id != "unknown":
            if comment_id in seen_ids:
                continue
            seen_ids.add(comment_id)
        yield comment
        replies = comment.get("replies") or []
        if replies:
            yield from _iter_comments(replies, seen_ids, visited_nodes)


def process_threads(posts: list[dict]):
    """
    Process threads by keeping only useful question + answer pairs

    Args:
        posts: list[dict]

    Returns:
        list[dict]
    """

    # Each useful answer will be paired in the same document with his matching question
    conversations = []

    for post in posts:
        seen_comment_ids: set[str] = set()
        visited_nodes: set[int] = set()
        for comment in _iter_comments(
            post.get("comments") or [], seen_comment_ids, visited_nodes
        ):
            comment_id = comment.get("id")
            if not comment_id or comment_id == "unknown":
                continue

            points = comment.get("points", 0) or 0
            content = comment.get("content") or ""

            # Keeping comments with at least 3 upvotes and a length greater than 20
            if points >= 3 and len(content) > 20:
                conversations.append(
                    {
                        "post_id": post["id"],
                        "reply_id": comment["id"],
                        "title": post["title"],
                        "question": post["content"],
                        "answer": content,
                        "created_at": comment.get("create_date"),
                        "upvotes": points,
                    }
                )

    return conversations


def reddit_threads_processor(output_dir: Path):
    """Start Reddit threads processor."""
    INPUT_FILE_PATH = output_dir / "raw" / "reddit_threads.json"
    OUTPUT_FILE_PATH = output_dir / "processed" / "reddit_threads.json"

    data = read_json_file(INPUT_FILE_PATH)

    filtered_data = process_threads(data["threads"])

    result = {"threads": filtered_data, "length": len(filtered_data)}

    saved = write_json_file(OUTPUT_FILE_PATH, result)


if __name__ == "__main__":
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    OUTPUT_DIR = Path(SCRIPT_DIR, "..", "output")

    reddit_threads_processor(OUTPUT_DIR)
