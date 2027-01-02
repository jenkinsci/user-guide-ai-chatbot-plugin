from data.preprocessing.jenkins_docs_processor import filter_content


def test_filter_content_keeps_pipeline_examples_page():
    url = "https://www.jenkins.io/doc/pipeline/examples/"
    html = (
        '<div class="app-container"><h1>Pipeline Examples</h1>'
        '<div class="toc" id="toc"><ul><li>Jobs In Parallel</li></ul></div>'
        '<div class="examples"><pre>parallel stepsForParallel</pre></div></div>'
    )

    result = filter_content([url], {url: html}, is_developer_content=False)

    content = result["doc/pipeline/examples/"]
    assert "Pipeline Examples" in content
    assert "parallel stepsForParallel" in content
    assert "Jobs In Parallel" not in content


def test_filter_content_prefers_main_column():
    url = "https://www.jenkins.io/doc/book/"
    html = (
        '<div class="app-container"><p>Menu</p>'
        '<div class="col-lg-9"><p>User content</p></div></div>'
    )

    result = filter_content([url], {url: html}, is_developer_content=False)

    assert "User content" in result["doc/book/"]
    assert "Menu" not in result["doc/book/"]
