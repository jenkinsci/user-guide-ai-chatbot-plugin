from data.preprocessing.discourse_topics_processor import process_topics
from tests.mock_data.mock_collector_output_data import COLLECTOR_OUTPUT_DISCOURSE_TOPICS


def _make_post(
    post_id: int,
    content: str = "Post text",
    *,
    is_solution: bool = False,
    hearts: int = 0,
    replies: list[dict] | None = None,
) -> dict:
    reactions = [{"id": "heart", "count": hearts}] if hearts else []
    return {
        "id": post_id,
        "content": content,
        "created_at": "2026-01-01T00:00:00Z",
        "url": f"/t/topic/{post_id}",
        "is_solution": is_solution,
        "reactions": reactions,
        "replies": replies or [],
    }


def test_process_topics_extracts_nested_replies_with_hearts_including_op_replies():
    topics = [
        {
            "topic_id": 10,
            "title": "Nested Answer Topic",
            "solutions": [],
            "posts": [
                _make_post(
                    1,
                    "Original question",
                    replies=[
                        _make_post(2, "Direct OP reply with two hearts", hearts=2)
                    ],
                ),
                _make_post(
                    3,
                    "Follow-up clarification",
                    hearts=0,
                    replies=[
                        _make_post(
                            4,
                            "Deep nested accepted answer without solutions list? No, hearts=3",
                            hearts=3,
                        )
                    ],
                ),
                _make_post(5, "Ignored low reaction reply", hearts=1),
            ],
        }
    ]

    processed = process_topics(topics)

    assert [(item["answer_id"], item["is_solution"]) for item in processed] == [
        (2, False),
        (4, False),
    ]
    assert processed[0]["question"] == "Original question"
    assert (
        processed[1]["answer"]
        == "Deep nested accepted answer without solutions list? No, hearts=3"
    )


def test_process_topics_uses_post_is_solution_when_solutions_list_is_empty():
    topics = [
        {
            "topic_id": 20,
            "title": "Nested post-level solution",
            "solutions": [],
            "posts": [
                _make_post(1, "Question"),
                _make_post(
                    2,
                    "Intermediate reply",
                    hearts=5,
                    replies=[_make_post(3, "Accepted nested fix", is_solution=True)],
                ),
            ],
        }
    ]

    processed = process_topics(topics)

    assert len(processed) == 1
    assert processed[0]["answer_id"] == 3
    assert processed[0]["is_solution"] is True
    assert processed[0]["answer"] == "Accepted nested fix"


def test_process_topics_deduplicates_top_level_and_post_solutions_and_skips_empty_posts():
    topics = [
        {"topic_id": 1, "title": "Empty", "solutions": [], "posts": []},
        {
            "topic_id": 2,
            "title": "Deduped",
            "solutions": [
                {
                    "id": 9,
                    "content": "Accepted answer",
                    "created_at": "2026-01-01T00:00:00Z",
                    "url": "/t/2/9",
                }
            ],
            "posts": [
                _make_post(1, "Question"),
                _make_post(9, "Accepted answer", is_solution=True, hearts=4),
            ],
        },
    ]

    processed = process_topics(topics)

    assert len(processed) == 1
    assert processed[0]["topic_id"] == 2
    assert processed[0]["answer_id"] == 9
    assert processed[0]["is_solution"] is True


def test_process_topics_preserves_expected_results_on_mock_collector_output():
    processed = process_topics(COLLECTOR_OUTPUT_DISCOURSE_TOPICS["topics"])

    assert [
        (item["topic_id"], item["answer_id"], item["is_solution"]) for item in processed
    ] == [
        (7329, 16858, True),
        (37029, 55651, False),
        (36799, 55389, True),
        (37029, 55651, False),
    ]


def test_process_topics_handles_cyclic_replies_and_missing_post_ids():
    op = _make_post(1, "Starter question")
    post_a = _make_post(2, "First helpful reply", hearts=2)
    post_b = _make_post(3, "Second helpful reply", hearts=3)
    no_id_wrapper = {
        "content": "missing id",
        "reactions": [{"id": "heart", "count": 5}],
        "replies": [],
    }
    post_a["replies"] = [post_b, no_id_wrapper]
    post_b["replies"] = [post_a, op]
    op["replies"] = [post_a]

    topics = [
        {
            "topic_id": 50,
            "title": "Cyclic topic",
            "solutions": [],
            "posts": [op, post_a],
        }
    ]

    processed = process_topics(topics)

    assert [item["answer_id"] for item in processed] == [2, 3]
