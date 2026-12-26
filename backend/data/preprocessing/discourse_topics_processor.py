from ..tools.common import read_json_file, write_json_file
from pathlib import Path
import os


def _iter_answer_posts(
    posts: list[dict], seen_ids: set, visited_nodes: set[int] | None = None
):
    """Yield all non-OP posts and nested replies across the topic tree safely."""
    if visited_nodes is None:
        visited_nodes = set()

    for post in posts:
        node_key = id(post)
        if node_key in visited_nodes:
            continue
        visited_nodes.add(node_key)

        post_id = post.get("id")
        if post_id is not None:
            if post_id in seen_ids:
                continue
            seen_ids.add(post_id)
            yield post

        replies = post.get("replies") or []
        if replies:
            yield from _iter_answer_posts(replies, seen_ids, visited_nodes)


def _build_processed_topic(topic: dict, answer: dict, is_solution: bool) -> dict:
    return {
        "topic_id": topic["topic_id"],
        "answer_id": answer["id"],
        "title": topic["title"],
        "question": topic["posts"][0].get("content", ""),
        "answer": answer["content"],
        "created_at": answer["created_at"],
        "url": answer["url"],
        "is_solution": is_solution,
    }


def process_topics(topics: list[dict]):
    """
    Process topics by keeping only useful question + answer pairs

    Args:
        topics: list[dict]

    Returns:
        list[dict]
    """

    topics_processed = []
    approval_reaction_ids = {"heart"}

    for topic in topics:
        posts = topic.get("posts") or []
        if not posts:
            continue

        starter_id = posts[0].get("id")
        seen_post_ids: set = {starter_id} if starter_id is not None else set()
        visited_nodes: set[int] = {id(posts[0])}
        answer_candidates = list(
            _iter_answer_posts(
                posts[0].get("replies") or [], seen_post_ids, visited_nodes
            )
        )
        answer_candidates.extend(
            _iter_answer_posts(posts[1:], seen_post_ids, visited_nodes)
        )

        topic_solutions = topic.get("solutions") or []
        seen_solution_ids = {
            sol["id"] for sol in topic_solutions if sol.get("id") is not None
        }

        for sol in topic_solutions:
            if sol.get("id") is not None:
                topics_processed.append(_build_processed_topic(topic, sol, True))

        for post in answer_candidates:
            if post.get("is_solution") and post.get("id") not in seen_solution_ids:
                seen_solution_ids.add(post["id"])
                topics_processed.append(_build_processed_topic(topic, post, True))

        if seen_solution_ids:
            continue

        # Keeping posts or nested replies with at least 2 approval reactions
        for post in answer_candidates:
            approval_reaction_found = sum(
                r.get("count", 0)
                for r in (post.get("reactions") or [])
                if r.get("id") in approval_reaction_ids
            )
            if approval_reaction_found >= 2:
                topics_processed.append(_build_processed_topic(topic, post, False))

    return topics_processed


def discourse_topics_processor(output_dir: Path):
    """Start Discourse topics processor."""

    INPUT_FILE_PATH = output_dir / "raw" / "discourse_topics.json"
    OUTPUT_FILE_PATH = output_dir / "processed" / "discourse_topics.json"

    data = read_json_file(INPUT_FILE_PATH)
    topics_processed = process_topics(data["topics"])

    result = {"topics": topics_processed, "length": len(topics_processed)}

    saved = write_json_file(OUTPUT_FILE_PATH, result)


if __name__ == "__main__":
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    OUTPUT_DIR = Path(SCRIPT_DIR, "..", "output")

    discourse_topics_processor(OUTPUT_DIR)
