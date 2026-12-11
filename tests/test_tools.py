"""Unit tests for the deterministic read-only SQLite tools."""

from __future__ import annotations

import json

import pytest

from src.tools import (
    MAX_ROWS,
    describe_table,
    execute_tool,
    list_tables,
    run_select_query,
)


def test_list_tables_returns_northwind_tables() -> None:
    result = list_tables()
    assert "error" not in result
    tables = result["tables"]
    assert "Orders" in tables
    assert "Customers" in tables
    assert "Order Details" in tables
    assert "Products" in tables
    assert "sqlite_sequence" not in tables


def test_describe_table_returns_schema_and_three_sample_rows() -> None:
    result = describe_table("Orders")
    assert "error" not in result
    assert result["table"] == "Orders"
    col_names = [c["name"] for c in result["columns"]]
    assert "OrderID" in col_names
    assert "OrderDate" in col_names
    assert len(result["sample_rows"]) == 3


def test_describe_table_case_insensitive_and_quoted_name() -> None:
    result = describe_table("order details")
    assert "error" not in result
    assert result["table"] == "Order Details"
    assert len(result["sample_rows"]) == 3


def test_describe_table_missing_returns_error() -> None:
    result = describe_table("NonExistentTable")
    assert "error" in result
    assert "does not exist" in result["error"]


def test_run_select_query_success_and_row_cap() -> None:
    result = run_select_query("SELECT OrderID, CustomerID FROM Orders ORDER BY OrderID")
    assert "error" not in result
    assert result["columns"] == ["OrderID", "CustomerID"]
    assert result["row_count"] == MAX_ROWS
    assert result["truncated"] is True


def test_run_select_query_allows_with_cte() -> None:
    sql = """
    WITH counts AS (
        SELECT ShipVia, COUNT(*) AS cnt FROM Orders GROUP BY ShipVia
    )
    SELECT * FROM counts ORDER BY cnt DESC
    """
    result = run_select_query(sql)
    assert "error" not in result
    assert result["row_count"] > 0


@pytest.mark.parametrize(
    "forbidden_sql",
    [
        "DELETE FROM Orders",
        "INSERT INTO Shippers (CompanyName) VALUES ('Test')",
        "UPDATE Products SET UnitPrice = 0",
        "DROP TABLE Orders",
        "ALTER TABLE Orders ADD COLUMN hack TEXT",
        "CREATE TABLE hack (id INT)",
        "PRAGMA writable_schema = ON",
        "SELECT 1; DROP TABLE Orders",
        "/* comment */ DELETE FROM Orders",
    ],
)
def test_run_select_query_rejects_write_and_unsafe_sql(forbidden_sql: str) -> None:
    result = run_select_query(forbidden_sql)
    assert "error" in result


def test_run_select_query_allows_forbidden_word_inside_string_literal() -> None:
    result = run_select_query("SELECT 'DELETE' AS label")
    assert "error" not in result
    assert result["rows"] == [{"label": "DELETE"}]


def test_run_select_query_bad_column_returns_sqlite_error() -> None:
    result = run_select_query("SELECT NoSuchColumn FROM Orders")
    assert "error" in result
    assert "SQLite error" in result["error"]


def test_execute_tool_dispatcher_returns_valid_json() -> None:
    raw = execute_tool("list_tables")
    parsed = json.loads(raw)
    assert "tables" in parsed

    unknown = json.loads(execute_tool("unknown_tool"))
    assert "error" in unknown
