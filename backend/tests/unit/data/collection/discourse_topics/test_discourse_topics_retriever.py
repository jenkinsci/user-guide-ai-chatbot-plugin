import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from data.collection.discourse_topics import discourse_topics_retriever as retriever
from data.collection.discourse_topics.models import SearchFilters


def _mock_json_response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = payload
    return resp


def test_fetch_topic_previews_passes_timeout_and_returns_topics():
    filters = SearchFilters("using-jenkins", "support", None)
    payload = {"topic_list": {"topics": [{"id": 1, "title": "Build Help"}]}}

    with patch(
        "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
        return_value=_mock_json_response(payload),
    ) as mock_get:
        topics = retriever.fetch_topic_previews(
            2, "https://community.jenkins.io", filters
        )

    assert topics == [{"id": 1, "title": "Build Help"}]
    mock_get.assert_called_once_with(
        "https://community.jenkins.io/c/using-jenkins/support.json",
        headers={"Accept": "application/json"},
        params={"page": 2},
        timeout=retriever.REQUEST_TIMEOUT,
    )


def test_fetch_topic_previews_reraises_request_exception_after_retries():
    filters = SearchFilters("using-jenkins", "support", None)

    with (
        patch(
            "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
            side_effect=requests.exceptions.Timeout("read timed out"),
        ) as mock_get,
        patch("data.collection.collection_utils.time.sleep") as mock_sleep,
    ):
        with pytest.raises(requests.exceptions.Timeout, match="read timed out"):
            retriever.fetch_topic_previews(0, "https://community.jenkins.io", filters)

    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2


def test_fetch_topic_collection_paginates_until_empty_list():
    filters = SearchFilters("using-jenkins", "support", None)
    pages = [
        [
            {
                "id": 10,
                "title": "First",
                "slug": "first",
                "reply_count": 1,
                "created_at": "2026-01-01",
            }
        ],
        [
            {
                "id": 11,
                "title": "Second",
                "slug": "second",
                "reply_count": 0,
                "created_at": "2026-01-02",
            }
        ],
        [],
    ]

    with patch(
        "data.collection.discourse_topics.discourse_topics_retriever.fetch_topic_previews",
        side_effect=pages,
    ) as mock_fetch:
        collection = retriever.fetch_topic_collection(
            "https://community.jenkins.io", filters
        )

    assert [t.id for t in collection.topics] == [10, 11]
    assert [call.args[0] for call in mock_fetch.call_args_list] == [0, 1, 2]


def test_fetch_topic_collection_recovers_after_transient_error_then_stops():
    filters = SearchFilters("using-jenkins", "support", None)
    side_effects = [
        [
            {
                "id": 10,
                "title": "Page 0",
                "slug": "p0",
                "reply_count": 0,
                "created_at": "2026-01-01",
            }
        ],
        requests.exceptions.ConnectionError("temporary reset"),
        [
            {
                "id": 11,
                "title": "Page 1",
                "slug": "p1",
                "reply_count": 0,
                "created_at": "2026-01-02",
            }
        ],
        [],
    ]

    with (
        patch(
            "data.collection.discourse_topics.discourse_topics_retriever.fetch_topic_previews",
            side_effect=side_effects,
        ) as mock_fetch,
        patch(
            "data.collection.discourse_topics.discourse_topics_retriever.time.sleep"
        ) as mock_sleep,
    ):
        collection = retriever.fetch_topic_collection(
            "https://community.jenkins.io", filters, max_page_retries=1
        )

    assert [t.id for t in collection.topics] == [10, 11]
    assert [call.args[0] for call in mock_fetch.call_args_list] == [0, 1, 1, 2]
    mock_sleep.assert_called_once_with(10)


def test_fetch_topic_collection_raises_instead_of_breaking_silently_on_network_failure():
    filters = SearchFilters("using-jenkins", "support", None)

    with (
        patch(
            "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
            side_effect=requests.exceptions.ConnectionError("dns failure"),
        ),
        patch("data.collection.collection_utils.time.sleep"),
        patch("data.collection.discourse_topics.discourse_topics_retriever.time.sleep"),
    ):
        with pytest.raises(requests.exceptions.ConnectionError, match="dns failure"):
            retriever.fetch_topic_collection(
                "https://community.jenkins.io", filters, max_page_retries=1
            )


def test_fetch_topic_details_extracts_nested_post_solutions_and_handles_none_accepted_answers():
    payload = {
        "id": 77,
        "title": "Pipeline issue",
        "accepted_answers": None,
        "post_stream": {
            "posts": [
                {
                    "id": 100,
                    "post_number": 1,
                    "username": "op",
                    "cooked": "<p>Question</p>",
                    "created_at": "2026-01-01T00:00:00Z",
                    "accepted_answer": False,
                    "reply_to_post_number": None,
                    "reactions": [],
                    "post_url": "/t/77/1",
                },
                {
                    "id": 101,
                    "post_number": 2,
                    "username": "helper",
                    "cooked": "<p>Fix in nested reply</p>",
                    "created_at": "2026-01-01T01:00:00Z",
                    "accepted_answer": True,
                    "reply_to_post_number": 1,
                    "reactions": [{"id": "heart", "count": 1}],
                    "post_url": "/t/77/2",
                },
            ]
        },
    }

    with patch(
        "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
        return_value=_mock_json_response(payload),
    ) as mock_get:
        topic = retriever.fetch_topic_details("https://community.jenkins.io", 77)

    assert topic is not None
    mock_get.assert_called_once_with(
        "https://community.jenkins.io/t/77.json",
        headers={"Accept": "application/json"},
        timeout=retriever.REQUEST_TIMEOUT,
    )
    assert [s.id for s in topic.solutions] == [101]
    assert topic.solutions[0].topic_id == 77
    assert topic.solutions[0].url == "/t/77/2"


def test_fetch_topic_details_deduplicates_top_level_and_post_solutions():
    payload = {
        "id": 88,
        "title": "Existing solution",
        "accepted_answers": [
            {
                "id": 201,
                "username": "helper",
                "cooked": "<p>Answer</p>",
                "topic_id": 88,
                "url": "/t/88/2",
                "created_at": "2026-01-01T01:00:00Z",
                "reactions": [],
            }
        ],
        "post_stream": {
            "posts": [
                {
                    "id": 200,
                    "post_number": 1,
                    "username": "op",
                    "cooked": "<p>Q</p>",
                    "created_at": "2026-01-01T00:00:00Z",
                    "accepted_answer": False,
                    "reply_to_post_number": None,
                    "reactions": [],
                    "post_url": "/t/88/1",
                },
                {
                    "id": 201,
                    "post_number": 2,
                    "username": "helper",
                    "cooked": "<p>Answer</p>",
                    "created_at": "2026-01-01T01:00:00Z",
                    "accepted_answer": True,
                    "reply_to_post_number": 1,
                    "reactions": [],
                    "post_url": "/t/88/2",
                },
            ]
        },
    }

    with patch(
        "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
        return_value=_mock_json_response(payload),
    ):
        topic = retriever.fetch_topic_details("https://community.jenkins.io", 88)

    assert topic is not None
    assert [s.id for s in topic.solutions] == [201]


def test_fetch_topic_details_returns_none_after_retries_fail():
    with (
        patch(
            "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
            side_effect=requests.exceptions.HTTPError("404 not found"),
        ),
        patch("data.collection.collection_utils.time.sleep"),
    ):
        assert (
            retriever.fetch_topic_details("https://community.jenkins.io", 999) is None
        )


def test_fetch_topic_previews_and_details_handle_null_or_non_dict_payloads():
    filters = SearchFilters("using-jenkins", "support", None)

    with patch(
        "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
        side_effect=[
            _mock_json_response(["unexpected"]),
            _mock_json_response({"topic_list": None}),
            _mock_json_response(["unexpected"]),
        ],
    ):
        assert (
            retriever.fetch_topic_previews(0, "https://community.jenkins.io", filters)
            == []
        )
        assert (
            retriever.fetch_topic_previews(0, "https://community.jenkins.io", filters)
            == []
        )
        assert retriever.fetch_topic_details("https://community.jenkins.io", 55) is None


def test_fetch_topic_details_handles_missing_solution_topic_id_and_self_reply_cycle():
    payload = {
        "id": 91,
        "title": "Self-reply cycle",
        "accepted_answers": [
            {
                "id": 301,
                "username": "helper",
                "cooked": "<p>Answer</p>",
                "url": "/t/91/2",
                "created_at": "2026-01-01T01:00:00Z",
                "reactions": [],
            }
        ],
        "post_stream": {
            "posts": [
                {
                    "id": 300,
                    "post_number": 1,
                    "username": "op",
                    "cooked": "<p>Question</p>",
                    "created_at": "2026-01-01T00:00:00Z",
                    "accepted_answer": False,
                    "reply_to_post_number": 1,
                    "reactions": [],
                    "post_url": "/t/91/1",
                },
                {
                    "id": 301,
                    "post_number": 2,
                    "username": "helper",
                    "cooked": "<p>Answer</p>",
                    "created_at": "2026-01-01T01:00:00Z",
                    "accepted_answer": True,
                    "reply_to_post_number": 2,
                    "reactions": [],
                    "post_url": "/t/91/2",
                },
            ]
        },
    }

    with patch(
        "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
        return_value=_mock_json_response(payload),
    ):
        topic = retriever.fetch_topic_details("https://community.jenkins.io", 91)

    assert topic is not None
    assert [s.id for s in topic.solutions] == [301]
    assert topic.solutions[0].topic_id == 91


def test_discourse_topics_retriever_handles_empty_posts_preview(tmp_path):
    previews = [
        {
            "id": tid,
            "title": f"Topic {tid}",
            "slug": f"t-{tid}",
            "reply_count": 0,
            "created_at": "2026-01-01",
        }
        for tid in (101, 102, 103)
    ]
    post = lambda pid: {
        "id": pid,
        "post_number": 1,
        "username": "user",
        "cooked": f"<p>Post {pid}</p>",
        "created_at": "2026-01-01T00:00:00Z",
        "accepted_answer": False,
        "reply_to_post_number": None,
        "reactions": [],
        "post_url": f"/t/{pid}/1",
    }
    details = {
        101: {
            "id": 101,
            "title": "Topic 101",
            "accepted_answers": [],
            "post_stream": {"posts": [post(1)]},
        },
        102: {
            "id": 102,
            "title": "Topic 102",
            "accepted_answers": [],
            "post_stream": {"posts": []},
        },
        103: {
            "id": 103,
            "title": "Topic 103",
            "accepted_answers": [],
            "post_stream": {"posts": [post(3)]},
        },
    }

    def fake_get(url, headers=None, params=None, timeout=None):
        if params is not None:
            return _mock_json_response(
                {"topic_list": {"topics": previews if params.get("page") == 0 else []}}
            )
        tid = int(url.removesuffix(".json").rsplit("/", 1)[-1])
        return _mock_json_response(details[tid])

    with (
        patch(
            "data.collection.discourse_topics.discourse_topics_retriever.requests.get",
            side_effect=fake_get,
        ),
        patch("data.collection.discourse_topics.discourse_topics_retriever.time.sleep"),
    ):
        retriever.discourse_topics_retriever(tmp_path)

    saved = json.loads(
        (tmp_path / "raw" / "discourse_topics.json").read_text(encoding="utf-8")
    )
    assert [t["topic_id"] for t in saved["topics"]] == [101, 102, 103]
