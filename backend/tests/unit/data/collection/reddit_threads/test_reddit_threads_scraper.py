from unittest.mock import MagicMock, patch

import requests

from data.collection.reddit_threads import reddit_threads_scraper as scraper
from data.collection.reddit_threads.models import Section


def _mock_html_response(html: str) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.text = html
    return resp


def test_scrape_subreddit_threads_passes_timeout_skips_bad_things_and_paginates():
    page1_html = """
    <html><body>
      <div class="thing promoted" data-type="link"><a class="title">Ad without id</a></div>
      <div class="thing" id="nounderscore"><a class="title">Bad id</a></div>
      <div class="thing" id="thing_t3_abc"><a class="title">Valid thread 1</a></div>
      <span class="next-button"><a href="https://old.reddit.com/r/jenkinsci/?after=t3_abc">next</a></span>
    </body></html>
    """
    page2_html = """
    <html><body>
      <div class="thing" id="thing_t3_def"><a class="title">Valid thread 2</a></div>
    </body></html>
    """

    with (
        patch(
            "data.collection.reddit_threads.reddit_threads_scraper.requests.get",
            side_effect=[
                _mock_html_response(page1_html),
                _mock_html_response(page2_html),
            ],
        ) as mock_get,
        patch(
            "data.collection.reddit_threads.reddit_threads_scraper.sleep"
        ) as mock_sleep,
    ):
        threads = scraper.scrape_subreddit_threads("jenkinsci", Section.Hot, n_pages=5)

    assert [(t.id, t.title) for t in threads] == [
        ("t3_abc", "Valid thread 1"),
        ("t3_def", "Valid thread 2"),
    ]
    assert mock_get.call_count == 2
    for call in mock_get.call_args_list:
        assert call.kwargs["timeout"] == scraper.REQUEST_TIMEOUT
    mock_sleep.assert_called_once_with(4)


def test_scrape_subreddit_threads_handles_request_error_cleanly():
    with patch(
        "data.collection.reddit_threads.reddit_threads_scraper.requests.get",
        side_effect=requests.exceptions.Timeout("timed out"),
    ):
        threads = scraper.scrape_subreddit_threads("jenkinsci", Section.New, n_pages=2)

    assert threads == []


def test_scrape_thread_details_scopes_comment_fields_and_avoids_string_none():
    thread_html = """
    <html><body>
      <span class="redditname"><a href="/r/jenkinsci">jenkinsci</a></span>
      <div id="siteTable">
        <div class="thing" id="thing_t3_xyz">
          <a class="title">Agent offline</a>
          <a class="author">op_user</a>
          <div class="score unvoted">12 points</div>
          <time datetime="2026-01-01T10:00:00+00:00"></time>
          <a class="bylink comments">3 comments</a>
        </div>
      </div>
      <div class="commentarea">
        <div class="comment" data-fullname="t1_deleted_parent">
          <div class="entry"><span class="tagline">[deleted]</span></div>
          <div class="child">
            <div class="comment" data-fullname="t1_child">
              <div class="entry">
                <a class="author">child_user</a>
                <span class="score unvoted">42 points</span>
                <time datetime="2026-01-01T11:00:00+00:00"></time>
                <div class="usertext-body"><div class="md"><p>Check JNLP port 50000</p></div></div>
              </div>
              <div class="child">
                <div class="comment" data-fullname="t1_hidden_grandchild">
                  <div class="entry">
                    <a class="author">grandchild_user</a>
                    <span class="score unvoted">score hidden</span>
                    <time datetime="2026-01-01T12:00:00+00:00"></time>
                    <div class="usertext-body"><div class="md"><p>Worked for me</p></div></div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div class="comment morechildren"><span>load more comments</span></div>
      </div>
    </body></html>
    """

    with patch(
        "data.collection.reddit_threads.reddit_threads_scraper.requests.get",
        return_value=_mock_html_response(thread_html),
    ) as mock_get:
        details = scraper.scrape_thread_details("t3_xyz")

    assert details is not None
    mock_get.assert_called_once_with(
        "https://old.reddit.com/comments/xyz/",
        headers=scraper.HEADERS,
        timeout=scraper.REQUEST_TIMEOUT,
    )
    assert details.content == ""
    assert details.points == 12
    assert details.comments_qty == 3
    assert [c.id for c in details.comments] == [
        "t1_deleted_parent",
        "t1_child",
        "t1_hidden_grandchild",
    ]

    deleted_parent, child, grandchild = details.comments
    assert deleted_parent.author.username == "[deleted]"
    assert deleted_parent.content == ""
    assert deleted_parent.points == 0
    assert deleted_parent.create_date is None
    assert deleted_parent.parent_id == "t3_xyz"

    assert child.author.username == "child_user"
    assert child.points == 42
    assert "Check JNLP port 50000" in child.content
    assert child.parent_id == "t1_deleted_parent"

    assert grandchild.author.username == "grandchild_user"
    assert grandchild.points == 0
    assert grandchild.parent_id == "t1_child"


def test_scrape_thread_details_accepts_short_id_and_returns_none_on_exhausted_retries():
    with (
        patch(
            "data.collection.reddit_threads.reddit_threads_scraper.requests.get",
            side_effect=requests.exceptions.Timeout("timeout"),
        ) as mock_get,
        patch("data.collection.collection_utils.time.sleep"),
    ):
        result = scraper.scrape_thread_details("abc123")

    assert result is None
    assert mock_get.call_count == 3
    assert mock_get.call_args.args[0] == "https://old.reddit.com/comments/abc123/"
    assert mock_get.call_args.kwargs["timeout"] == scraper.REQUEST_TIMEOUT


def test_scrape_thread_details_parent_without_fullname_falls_back_to_thread_id():
    thread_html = """
    <html><body>
      <span class="redditname"><a href="/r/jenkinsci">jenkinsci</a></span>
      <div id="siteTable">
        <div class="thing" id="thing_t3_fallback">
          <a class="title">Parent without fullname</a>
        </div>
      </div>
      <div class="commentarea">
        <div class="comment">
          <div class="entry"><span class="tagline">[deleted]</span></div>
          <div class="child">
            <div class="comment" data-fullname="t1_nested_ok">
              <div class="entry">
                <a class="author">helper</a>
                <div class="usertext-body"><p>Helpful reply</p></div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </body></html>
    """

    with patch(
        "data.collection.reddit_threads.reddit_threads_scraper.requests.get",
        return_value=_mock_html_response(thread_html),
    ):
        details = scraper.scrape_thread_details("t3_fallback")

    assert details is not None
    child = [c for c in details.comments if c.id == "t1_nested_ok"][0]
    assert child.parent_id == "t3_fallback"
