"""Deterministic read-only SQLite tools for the ERP Data Analyst Agent.

Every tool returns a JSON-serializable dict (and never raises unhandled
exceptions on bad input or SQL errors; instead it returns {"error": "..."}).
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.config import get_db_path

MAX_ROWS = 50
SAMPLE_ROW_LIMIT = 3

FORBIDDEN_SQL_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "REPLACE",
        "TRUNCATE",
        "ATTACH",
        "DETACH",
        "VACUUM",
        "REINDEX",
        "PRAGMA",
    }
)


def _connect_readonly(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open the SQLite database strictly in read-only mode (mode=ro)."""
    resolved = Path(db_path) if db_path is not None else get_db_path()
    if not resolved.exists():
        raise FileNotFoundError(f"Database file not found: {resolved}")
    uri = f"file:{resolved.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _sanitize_value(value: Any) -> Any:
    """Ensure SQLite cell values are JSON-serializable."""
    if isinstance(value, bytes):
        return f"<binary {len(value)} bytes>"
    return value


def _strip_sql_comments_and_strings(sql: str) -> str:
    """Remove string literals and comments so keyword checks don't false-positive."""
    # Remove /* ... */ block comments
    cleaned = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    # Remove -- ... line comments
    cleaned = re.sub(r"--[^\r\n]*", " ", cleaned)
    # Replace single-quoted and double-quoted literals with empty placeholders
    cleaned = re.sub(r"'(?:''|[^'])*'", "''", cleaned)
    return cleaned


def validate_select_sql(sql: str) -> Tuple[bool, str]:
    """Validate that `sql` is a single read-only SELECT (or WITH ... SELECT) query."""
    if not isinstance(sql, str) or not sql.strip():
        return False, "SQL query must be a non-empty string."

    stripped = sql.strip()
    # Strip trailing semicolon if it's the only one
    if stripped.endswith(";"):
        stripped = stripped[:-1].strip()

    cleaned = _strip_sql_comments_and_strings(stripped)

    if ";" in cleaned:
        return False, "Multiple SQL statements are not allowed."

    tokens = re.findall(r"[A-Za-z_]+", cleaned.upper())
    if not tokens:
        return False, "SQL query contains no recognizable keywords."

    if tokens[0] not in {"SELECT", "WITH"}:
        return False, f"Only SELECT queries are allowed (got '{tokens[0]}')."

    forbidden_found = [tok for tok in tokens if tok in FORBIDDEN_SQL_KEYWORDS]
    if forbidden_found:
        unique = ", ".join(sorted(set(forbidden_found)))
        return False, f"Read-only violation: forbidden keyword(s) {unique} are not allowed."

    return True, ""


def list_tables(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return all user table names in the SQLite database."""
    try:
        with _connect_readonly(db_path) as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            ).fetchall()
            return {"tables": [row["name"] for row in rows]}
    except Exception as exc:
        return {"error": str(exc)}


def describe_table(table: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return columns, types, and 3 sample rows for a given table."""
    if not isinstance(table, str) or not table.strip():
        return {"error": "Parameter 'table' must be a non-empty table name."}

    try:
        tables_result = list_tables(db_path=db_path)
        if "error" in tables_result:
            return tables_result

        available = tables_result["tables"]
        # Case-insensitive lookup to handle minor casing differences
        match = next((t for t in available if t.lower() == table.strip().lower()), None)
        if match is None:
            return {
                "error": f"Table '{table}' does not exist. Available tables: {', '.join(available)}"
            }

        quoted_table = '"' + match.replace('"', '""') + '"'
        with _connect_readonly(db_path) as conn:
            col_rows = conn.execute(f"PRAGMA table_info({quoted_table})").fetchall()
            columns = [
                {
                    "name": r["name"],
                    "type": r["type"] or "ANY",
                    "notnull": bool(r["notnull"]),
                    "primary_key": bool(r["pk"]),
                }
                for r in col_rows
            ]

            sample_cursor = conn.execute(
                f"SELECT * FROM {quoted_table} LIMIT {SAMPLE_ROW_LIMIT}"
            )
            sample_rows = [
                {k: _sanitize_value(row[k]) for k in row.keys()}
                for row in sample_cursor.fetchall()
            ]

        return {
            "table": match,
            "columns": columns,
            "sample_rows": sample_rows,
        }
    except Exception as exc:
        return {"error": str(exc)}


def run_select_query(
    sql: str,
    db_path: Optional[Path] = None,
    max_rows: int = MAX_ROWS,
) -> Dict[str, Any]:
    """Execute a read-only SELECT query and return up to `max_rows` (default 50) rows."""
    is_valid, reason = validate_select_sql(sql)
    if not is_valid:
        return {"error": reason}

    try:
        with _connect_readonly(db_path) as conn:
            cursor = conn.execute(sql)
            fetched = cursor.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            rows_to_return = fetched[:max_rows]
            columns = [desc[0] for desc in (cursor.description or [])]
            rows = [
                {k: _sanitize_value(row[k]) for k in row.keys()}
                for row in rows_to_return
            ]

        return {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
        }
    except sqlite3.Error as exc:
        return {"error": f"SQLite error: {exc}"}
    except Exception as exc:
        return {"error": str(exc)}


TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_tables",
            "description": "List all available tables in the ERP SQLite database.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_table",
            "description": (
                "Inspect a table's schema (column names, types, primary keys) "
                "and return 3 sample rows. Always call this before querying a table."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "table": {
                        "type": "string",
                        "description": "Exact name of the table to inspect.",
                    }
                },
                "required": ["table"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_select_query",
            "description": (
                "Execute a read-only SQLite SELECT query against the ERP database. "
                "Returns up to 50 rows or an error message. Write queries are rejected."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "A valid SQLite SELECT (or WITH ... SELECT) query.",
                    }
                },
                "required": ["sql"],
            },
        },
    },
]


def execute_tool(
    name: str,
    arguments: Optional[Dict[str, Any]] = None,
    db_path: Optional[Path] = None,
) -> str:
    """Dispatch a tool call by name and return a JSON string."""
    args = arguments or {}
    if name == "list_tables":
        result = list_tables(db_path=db_path)
    elif name == "describe_table":
        result = describe_table(table=args.get("table", ""), db_path=db_path)
    elif name == "run_select_query":
        result = run_select_query(sql=args.get("sql", ""), db_path=db_path)
    else:
        result = {"error": f"Unknown tool: '{name}'"}
    return json.dumps(result, ensure_ascii=False, default=str)
