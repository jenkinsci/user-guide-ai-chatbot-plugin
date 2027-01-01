from agent.utils import format_workspace_tree


def _dir(name, *children, **extra):
    return {"name": name, "type": "directory", "children": list(children), **extra}


def test_format_workspace_tree():
    file_node = lambda name: {"name": name, "type": "file", "size": 1}
    deep = _dir(
        "src",
        _dir("main", _dir("java", file_node("App.java"), _dir("sub", truncated=True))),
    )
    assert format_workspace_tree([]) == "No workspace data found."
    out = format_workspace_tree(
        [
            {
                "workspaceId": "ws-1",
                "node": "",
                "tree": _dir("app", file_node("Jenkinsfile"), deep, truncated=True),
            },
            {"workspaceId": "ws-2", "node": None, "tree": _dir("w", truncated=True)},
            {"workspaceId": "ws-3", "node": "a", "tree": {}},
        ]
    )
    assert out.splitlines() == [
        "=== Workspace ID: ws-1 (Node: built-in) ===",
        "- Jenkinsfile",
        "- src/main/java/App.java",
        "- src/main/java/sub/ [truncated]",
        "- ... [truncated]",
        "",
        "=== Workspace ID: ws-2 (Node: unknown-node) ===",
        "- ... [truncated]",
        "",
        "=== Workspace ID: ws-3 (Node: a) ===",
        "  [Empty workspace]",
    ]
