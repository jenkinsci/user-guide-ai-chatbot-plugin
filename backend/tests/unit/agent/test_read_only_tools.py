import pytest
from langchain_core.tools import tool

from agent.agent import check_tools_are_read_only, declare_out_of_scope, ready_to_answer
from agent.tools.tools import get_tool_list


def test_every_tool_is_marked_read_only():
    tools = get_tool_list(1, {}, "") + [ready_to_answer, declare_out_of_scope]
    check_tools_are_read_only(tools)


def test_a_tool_without_the_mark_is_refused():
    @tool
    def restart_jenkins() -> str:
        """Pretend tool that would change Jenkins."""
        return ""

    with pytest.raises(ValueError, match="restart_jenkins"):
        check_tools_are_read_only([restart_jenkins])
