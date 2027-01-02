from unittest.mock import Mock, call

from data.collection.jenkins_docs import jenkins_docs_scraper as scraper


def test_crawl_follows_section_links_once(monkeypatch):
    start = scraper.BASE_URL + "book/pipeline/syntax/"
    target = scraper.BASE_URL + "pipeline/steps/pipeline-input-step/"
    guide = b"""
        <div class="col-lg-9">
          <a href="/doc/pipeline/steps/pipeline-input-step/#input-wait-for-interactive-input">Input step</a>
          <a href="/doc/pipeline/steps/pipeline-input-step#parameters">Parameters</a>
          <a href="#stages">Stages on this page</a>
          <a href="https://example.org/guide/#input">External guide</a>
        </div>
    """
    session = Mock()
    session.get.side_effect = [
        Mock(content=guide),
        Mock(content=b'<div class="col-lg-9">Input step reference</div>'),
    ]
    monkeypatch.setattr(scraper, "create_session_with_retries", lambda: session)
    monkeypatch.setattr(scraper, "get_current_jenkins_docs_version", lambda _: ("1", ""))
    monkeypatch.setattr(scraper, "visited_urls", set())
    monkeypatch.setattr(scraper, "data", {})

    scraper.crawl(start)

    assert session.get.call_args_list == [
        call(start, timeout=10),
        call(target, timeout=10),
    ]
    assert "Input step reference" in scraper.data["pages"][target]
