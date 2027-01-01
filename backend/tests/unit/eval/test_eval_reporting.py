import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from eval import conftest as eval_conftest
from eval.eval_tracker import EvaluationTracker


def test_eval_cost_key_matches_across_conftest_tracker_and_test_performance():
    config = SimpleNamespace()
    eval_conftest.pytest_configure(config)
    assert "cost" in config.eval_scores
    assert set(config.eval_scores) == set(EvaluationTracker().scores)

    perf_source = (
        Path(eval_conftest.__file__)
        .with_name("test_performance.py")
        .read_text(encoding="utf-8")
    )
    literals = {
        n.value for n in ast.walk(ast.parse(perf_source)) if isinstance(n, ast.Constant)
    }
    assert "cost" in literals and "cost_per_query" not in literals


@pytest.mark.parametrize("raw,expected", [("", 0.0), (" 2.5 ", 2.5)])
async def test_api_rate_limit_throttle(monkeypatch, raw, expected):
    monkeypatch.setattr(eval_conftest, "EVAL_THROTTLE_SECONDS", raw)
    sleep_mock = AsyncMock()
    with patch("eval.conftest.asyncio.sleep", sleep_mock):
        gen = eval_conftest.api_rate_limit_throttle.__wrapped__()
        await anext(gen)
        with pytest.raises(StopAsyncIteration):
            await anext(gen)
    sleep_mock.assert_awaited_once_with(expected)
