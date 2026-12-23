"""Unit and UI smoke tests for the Streamlit application and helpers."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"

from src.agent import AgentResponse, ToolStep
from src.ui_helpers import (
    EXAMPLE_QUESTIONS,
    dataframe_to_csv_bytes,
    prepare_chart_dataframe,
    resolve_api_key,
    rows_to_dataframe,
)


def test_resolve_api_key_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "env-key")
    secrets = {"OPENROUTER_API_KEY": "secret-key"}

    assert resolve_api_key("OPENROUTER_API_KEY", secrets, "session-key") == "session-key"
    assert resolve_api_key("OPENROUTER_API_KEY", secrets, "") == "env-key"

    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert resolve_api_key("OPENROUTER_API_KEY", secrets, "") == "secret-key"
    assert resolve_api_key("OPENROUTER_API_KEY", None, "") == ""


def test_rows_to_dataframe_and_csv_bytes() -> None:
    cols = ["Shipper", "TotalOrders"]
    rows = [
        {"TotalOrders": 5400, "Shipper": "Speedy Express"},
        {"TotalOrders": 5450, "Shipper": "United Package"},
    ]
    df = rows_to_dataframe(cols, rows)
    assert list(df.columns) == cols
    csv_text = dataframe_to_csv_bytes(df).decode("utf-8-sig")
    assert "Shipper,TotalOrders" in csv_text
    assert "Speedy Express,5400" in csv_text


def test_prepare_chart_dataframe_prefers_metric_over_id() -> None:
    df = pd.DataFrame(
        [
            {"ProductID": 1, "CategoryName": "Beverages", "Revenue": 1200.5},
            {"ProductID": 2, "CategoryName": "Dairy", "Revenue": 950.0},
        ]
    )
    prepared = prepare_chart_dataframe(df)
    assert prepared is not None
    chart_df, label_col, metric_cols = prepared
    assert label_col == "CategoryName"
    assert metric_cols == ["Revenue"]
    assert list(chart_df.index) == ["Beverages", "Dairy"]


def test_prepare_chart_dataframe_returns_none_for_single_row() -> None:
    df = pd.DataFrame([{"CategoryName": "Beverages", "Revenue": 1200.5}])
    assert prepare_chart_dataframe(df) is None


def test_streamlit_app_renders_example_and_resets(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_response = AgentResponse(
        answer="Speedy Express delivered 5,450 orders.",
        steps=[
            ToolStep(
                tool_name="list_tables",
                arguments={},
                result={"tables": ["Orders", "Shippers"]},
            ),
            ToolStep(
                tool_name="run_select_query",
                arguments={"sql": "SELECT ShipVia, COUNT(*) AS cnt FROM Orders GROUP BY ShipVia"},
                result={
                    "columns": ["ShipVia", "cnt"],
                    "rows": [{"ShipVia": "Speedy Express", "cnt": 5450}, {"ShipVia": "United", "cnt": 5300}],
                    "row_count": 2,
                    "truncated": False,
                },
            ),
        ],
        executed_sql="SELECT ShipVia, COUNT(*) AS cnt FROM Orders GROUP BY ShipVia",
        table_columns=["ShipVia", "cnt"],
        table_rows=[
            {"ShipVia": "Speedy Express", "cnt": 5450},
            {"ShipVia": "United", "cnt": 5300},
        ],
        truncated=False,
        request_count=2,
    )

    monkeypatch.setattr("src.agent.run_agent", lambda **kwargs: mock_response)

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception
    assert len(at.sidebar.selectbox) == 1
    assert len(at.sidebar.expander) >= 10

    # Click the first example question button
    example_btn = next(b for b in at.button if b.label == EXAMPLE_QUESTIONS[0])
    example_btn.click().run()
    assert not at.exception
    assert len(at.session_state["messages"]) == 2
    assert any("Speedy Express delivered 5,450 orders." in m.value for m in at.markdown)

    # Reset conversation using New Chat button
    reset_btn = next(b for b in at.button if b.label == "New Chat")
    reset_btn.click().run()
    assert not at.exception
    assert at.session_state["messages"] == []


def test_streamlit_app_handles_error_without_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    err_response = AgentResponse(
        answer="Rate limit reached (HTTP 429) on the free-tier API.",
        error="Rate limit reached (HTTP 429) on the free-tier API.",
        request_count=1,
    )
    monkeypatch.setattr("src.agent.run_agent", lambda **kwargs: err_response)

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    at.chat_input[0].set_value("How many orders?").run()

    assert not at.exception
    assert len(at.warning) >= 1
    assert any("429" in w.value for w in at.warning)
