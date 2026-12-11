"""Unit tests for the agent loop using a mocked OpenAI client."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, List

import httpx
from openai import RateLimitError

from src.agent import run_agent
from src.config import ModelConfig


def _make_tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> Any:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _make_completion(content: str | None = None, tool_calls: List[Any] | None = None) -> Any:
    msg = SimpleNamespace(content=content, tool_calls=tool_calls or [])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class _MockCompletions:
    def __init__(self, responses: List[Any]) -> None:
        self._responses = list(responses)
        self.calls: List[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


class _MockClient:
    def __init__(self, responses: List[Any]) -> None:
        self.chat = SimpleNamespace(completions=_MockCompletions(responses))


TEST_CONFIG = ModelConfig(
    provider="openrouter",
    model="test/model:free",
    base_url="https://example.com/v1",
    api_key="test-key",
)


def test_run_agent_multi_step_tool_loop() -> None:
    mock_client = _MockClient(
        [
            _make_completion(tool_calls=[_make_tool_call("c1", "list_tables", {})]),
            _make_completion(
                tool_calls=[
                    _make_tool_call(
                        "c2",
                        "run_select_query",
                        {"sql": "SELECT COUNT(*) AS total_orders FROM Orders"},
                    )
                ]
            ),
            _make_completion(content="There are 16,282 orders in the database."),
        ]
    )

    response = run_agent(
        "How many orders are there?",
        model_config=TEST_CONFIG,
        client=mock_client,
    )

    assert response.error is None
    assert "16,282" in response.answer
    assert response.request_count == 3
    assert len(response.steps) == 2
    assert response.steps[0].tool_name == "list_tables"
    assert response.steps[1].tool_name == "run_select_query"
    assert response.executed_sql == "SELECT COUNT(*) AS total_orders FROM Orders"
    assert response.table_columns == ["total_orders"]
    assert response.table_rows[0]["total_orders"] == 16282


def test_run_agent_handles_rate_limit_gracefully() -> None:
    req = httpx.Request("POST", "https://example.com/v1/chat/completions")
    resp = httpx.Response(429, request=req)
    rate_err = RateLimitError("Rate limit exceeded", response=resp, body=None)

    mock_client = _MockClient([rate_err])
    response = run_agent(
        "How many orders?",
        model_config=TEST_CONFIG,
        client=mock_client,
    )

    assert response.error is not None
    assert "429" in response.answer
    assert "Traceback" not in response.answer


def test_run_agent_empty_question_returns_friendly_message() -> None:
    response = run_agent("   ", model_config=TEST_CONFIG)
    assert response.error == "Empty question."
    assert "Please enter a question" in response.answer
