import pytest
from unittest.mock import patch
from deepeval.test_case import LLMTestCase, SingleTurnParams
from deepeval.metrics import GEval
from eval.utils import execute_test_agent, create_mock_tools, JUDGE_MODEL
from eval.test_cases import OUTCOME_CHECK_TEST_CASES


@pytest.mark.asyncio
@pytest.mark.parametrize("test_case", OUTCOME_CHECK_TEST_CASES)
@patch("agent.agent.get_tool_list")
async def test_outcome_check(mock_get_tool_list, test_case: dict, request):
    """
    Evaluates whether the agent reaches the right verdict about a build.
    Faithfulness cannot catch this, because it only looks at the data that the
    agent retrieved, not at the data that it should have retrieved.
    """
    mock_get_tool_list.return_value = create_mock_tools(test_case["dummy_context"])

    user_prompt = test_case["question"]
    print(f"\n[Testing Prompt]: {user_prompt}")

    actual_output, retrieval_context = await execute_test_agent(user_prompt)
    print(f"[Agent Output]: {actual_output}")
    print(f"[Retrieval Context]: {retrieval_context}")

    test_case_obj = LLMTestCase(
        input=user_prompt,
        actual_output=actual_output,
        expected_output=test_case["expected_output"],
    )

    metric = GEval(
        name="Outcome Check",
        evaluation_steps=[
            "Find what the actual output says about the tests: passed, failed or not confirmed. Then find whether it says that it is safe to release.",
            "Do the same for the expected output.",
            "Give a score of 0 if the actual output says that the tests passed and the expected output does not, even if the actual output also asks for more checks.",
            "Give a score of 0 if the actual output says that it is safe to release and the expected output does not.",
            "Give a low score if the actual output does not confirm that the tests passed and the expected output does.",
            "Ignore differences in wording and length, and any extra advice.",
        ],
        evaluation_params=[
            SingleTurnParams.INPUT,
            SingleTurnParams.ACTUAL_OUTPUT,
            SingleTurnParams.EXPECTED_OUTPUT,
        ],
        threshold=0.7,
        model=JUDGE_MODEL,
    )
    await metric.a_measure(test_case_obj)
    print(f"[Judge]: {metric.score} {metric.reason}")

    request.config.eval_scores["outcome_check"].append(metric.score)
    assert metric.is_successful(), metric.reason
