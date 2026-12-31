import pytest
from unittest.mock import patch
from eval.utils import execute_test_agent, create_mock_tools
from eval.test_cases import FAILED_TESTS_CASE


@pytest.mark.asyncio
@patch("agent.agent.get_tool_list")
async def test_answer_names_the_failed_tests(mock_get_tool_list):
    mock_get_tool_list.return_value = create_mock_tools(
        FAILED_TESTS_CASE["dummy_context"]
    )

    actual_output, _ = await execute_test_agent(FAILED_TESTS_CASE["question"])

    assert "testDivideByZero" in actual_output
    assert "testTimezone" in actual_output
