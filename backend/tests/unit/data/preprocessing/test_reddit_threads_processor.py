from data.preprocessing.reddit_threads_processor import process_threads
from tests.mock_data.mock_collector_output_data import COLLECTOR_OUTPUT_REDDIT_THREADS


def _make_comment(
    cid: str,
    points: int,
    content: str = "Detailed troubleshooting explanation that is long enough.",
    replies: list[dict] | None = None,
) -> dict:
    return {
        "id": cid,
        "points": points,
        "content": content,
        "create_date": "2026-01-01T00:00:00+00:00",
        "replies": replies or [],
    }


def test_process_threads_extracts_beyond_first_three_and_nested_replies_with_comment_upvotes():
    threads = [
        {
            "id": "t3_100",
            "title": "Jenkins agent disconnects",
            "content": "How do I fix frequent disconnects?",
            "points": 1,
            "comments": [
                _make_comment("t1_1", points=1),
                _make_comment("t1_2", points=0),
                _make_comment("t1_3", points=2),
                _make_comment(
                    "t1_4",
                    points=9,
                    content="Fourth top-level comment with high upvotes should be kept.",
                ),
                _make_comment(
                    "t1_5",
                    points=0,
                    replies=[
                        _make_comment(
                            "t1_nested",
                            points=7,
                            content="Nested answer under low-score parent should be kept.",
                        )
                    ],
                ),
            ],
        }
    ]

    processed = process_threads(threads)

    assert [(c["reply_id"], c["upvotes"]) for c in processed] == [
        ("t1_4", 9),
        ("t1_nested", 7),
    ]


def test_process_threads_skips_unknown_short_and_duplicate_comments():
    short_text = "too short"
    valid_child = _make_comment(
        "t1_child",
        points=4,
        content="Valid reply nested under an unknown parent node.",
    )
    threads = [
        {
            "id": "t3_200",
            "title": "Duplicate & unknown handling",
            "content": "Question",
            "points": 99,
            "comments": [
                _make_comment(
                    "unknown",
                    points=10,
                    content="Unknown comment ID must not be emitted directly.",
                    replies=[valid_child],
                ),
                _make_comment("t1_short", points=12, content=short_text),
                valid_child,
            ],
        }
    ]

    processed = process_threads(threads)

    assert [(c["reply_id"], c["upvotes"]) for c in processed] == [("t1_child", 4)]


def test_process_threads_on_mock_collector_output_keeps_nested_answers_and_comment_points():
    processed = process_threads(COLLECTOR_OUTPUT_REDDIT_THREADS["threads"])

    assert [(c["post_id"], c["reply_id"], c["upvotes"]) for c in processed] == [
        ("t3_1c8ndik", "t1_l0gkuz6", 3),
        ("t3_xqlayx", "t1_iqa23r5", 4),
        ("t3_xqlayx", "t1_iq9z6mr", 4),
        ("t3_143ltcv", "t1_jnd54gh", 4),
    ]


def test_process_threads_guards_cyclic_unknown_or_missing_id_comments():
    unknown_node = _make_comment(
        "unknown",
        points=10,
        content="Unknown parent node that forms a cycle.",
    )
    missing_id_node = {
        "points": 12,
        "content": "Comment missing id field completely.",
        "create_date": "2026-01-01T00:00:00+00:00",
        "replies": [unknown_node],
    }
    valid_child = _make_comment(
        "t1_ok",
        points=5,
        content="Valid reply reached before cycle stops recursion cleanly.",
    )
    unknown_node["replies"] = [missing_id_node, valid_child]

    threads = [
        {
            "id": "t3_300",
            "title": "Cyclic comments",
            "content": "Question",
            "points": 1,
            "comments": [unknown_node],
        }
    ]

    processed = process_threads(threads)

    assert [(c["reply_id"], c["upvotes"]) for c in processed] == [("t1_ok", 5)]
