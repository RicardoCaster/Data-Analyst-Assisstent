"""Pure helper utilities supporting the Streamlit UI."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Mapping, Optional, Tuple

import pandas as pd

EXAMPLE_QUESTIONS: Tuple[str, ...] = (
    "How many orders did each shipper deliver?",
    "Which product category generated the highest total sales?",
    "Who are the top 5 customers by revenue in the last quarter?",
    "What is the profit margin for each product?",
)


def resolve_api_key(
    env_name: str,
    secrets: Optional[Mapping[str, Any]] = None,
    session_override: str = "",
) -> str:
    """Resolve an API key from session input, environment, or Streamlit Secrets."""
    if session_override and session_override.strip():
        return session_override.strip()

    env_val = os.getenv(env_name, "").strip()
    if env_val:
        return env_val

    if secrets is not None:
        try:
            secret_val = secrets.get(env_name, "")
            if isinstance(secret_val, str) and secret_val.strip():
                return secret_val.strip()
        except Exception:
            return ""

    return ""


def rows_to_dataframe(
    columns: List[str],
    rows: List[Dict[str, Any]],
) -> pd.DataFrame:
    """Convert tool result rows and column list into a DataFrame."""
    if not rows:
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame(rows)
    if columns:
        ordered = [col for col in columns if col in df.columns]
        if ordered:
            df = df[ordered]
    return df


def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Encode a DataFrame as UTF-8 CSV bytes (with BOM for Excel compatibility)."""
    return df.to_csv(index=False).encode("utf-8-sig")


def prepare_chart_dataframe(
    df: pd.DataFrame,
) -> Optional[Tuple[pd.DataFrame, str, List[str]]]:
    """Identify a label column and numeric value column(s) for a simple bar chart.

    Returns (indexed_df, label_col, numeric_cols) or None if not cleanly chartable.
    """
    if df.empty or len(df) < 2 or len(df) > 25:
        return None

    numeric_cols = [
        col
        for col in df.columns
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col])
    ]
    if not numeric_cols:
        return None

    # Prefer non-ID numeric columns when both ID and metric columns exist
    metric_cols = [
        col for col in numeric_cols if not col.lower().endswith("id")
    ] or numeric_cols

    non_numeric_cols = [col for col in df.columns if col not in numeric_cols]
    if not non_numeric_cols:
        return None

    label_col = non_numeric_cols[0]
    chart_df = df[[label_col] + metric_cols].copy()
    chart_df[label_col] = chart_df[label_col].astype(str)
    chart_df = chart_df.set_index(label_col)
    return chart_df, label_col, metric_cols
