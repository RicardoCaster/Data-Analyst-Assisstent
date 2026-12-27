"""Streamlit web application for the AI Data Analyst Assistant (Project 3)."""

from __future__ import annotations

import os
from typing import Any, Dict, List

import streamlit as st

from src.agent import AgentResponse, run_agent
from src.config import PROVIDERS, get_db_path, get_model_config, list_configured_models
from src.tools import describe_table, list_tables
from src.ui_helpers import (
    EXAMPLE_QUESTIONS,
    dataframe_to_csv_bytes,
    prepare_chart_dataframe,
    resolve_api_key,
    rows_to_dataframe,
)

st.set_page_config(
    page_title="ERP Data Analyst Assistant",
    page_icon="📊",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def _load_table_names() -> List[str]:
    result = list_tables()
    if "error" in result:
        return []
    return result.get("tables", [])


@st.cache_data(show_spinner=False)
def _load_table_schema(table_name: str) -> Dict[str, Any]:
    return describe_table(table_name)


def _get_secrets_safely() -> Any:
    try:
        return st.secrets
    except Exception:
        return None


def _init_session_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "pending_question" not in st.session_state:
        st.session_state.pending_question = None


def _reset_chat() -> None:
    st.session_state.messages = []
    st.session_state.pending_question = None


def _render_sidebar() -> tuple[str, str, str]:
    """Render sidebar controls: model selector, API key status, and DB schema."""
    secrets = _get_secrets_safely()
    options = list_configured_models()

    with st.sidebar:
        st.header("Settings")

        explicit_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
        default_provider = explicit_provider or "groq"
        default_model = os.getenv("LLM_MODEL", "").strip()
        default_idx = 0
        matched_explicit = False
        if explicit_provider:
            for idx, opt in enumerate(options):
                if opt["provider"] == default_provider and (
                    not default_model or opt["model"] == default_model
                ):
                    default_idx = idx
                    matched_explicit = True
                    break
        if not matched_explicit:
            # Prefer the first model whose provider has an API key configured.
            for idx, opt in enumerate(options):
                spec_env = PROVIDERS[opt["provider"]].api_key_env
                if resolve_api_key(spec_env, secrets=secrets):
                    default_idx = idx
                    break

        selected_idx = st.selectbox(
            "Model",
            options=list(range(len(options))),
            index=default_idx,
            format_func=lambda i: options[i]["label"],
            help="Switch between configured free-tier LLM providers and models.",
        )
        chosen = options[selected_idx]
        provider = chosen["provider"]
        model = chosen["model"]
        spec = PROVIDERS[provider]

        detected_key = resolve_api_key(spec.api_key_env, secrets=secrets)
        if detected_key:
            st.success(f"API key configured ({spec.api_key_env}).")
            session_key = ""
        else:
            st.warning(
                f"No `{spec.api_key_env}` found in `.env` or Secrets."
            )
            session_key = st.text_input(
                f"Session {spec.api_key_env} (optional)",
                type="password",
                help="Stored only in memory for this browser session.",
            )

        effective_key = resolve_api_key(
            spec.api_key_env,
            secrets=secrets,
            session_override=session_key,
        )

        st.divider()
        st.subheader("Database Tables (Read-Only)")
        db_path = get_db_path()
        st.caption(f"Source: `{db_path.name}` (max 50 rows/query)")

        tables = _load_table_names()
        if not tables:
            st.error("Unable to load database tables.")
        else:
            for tbl in tables:
                with st.expander(tbl, expanded=False):
                    schema = _load_table_schema(tbl)
                    if "error" in schema:
                        st.caption(schema["error"])
                    else:
                        cols_md = "\n".join(
                            f"- `{c['name']}` ({c['type']})"
                            for c in schema.get("columns", [])
                        )
                        st.markdown(cols_md)

    return provider, model, effective_key


def _render_assistant_message(msg: Dict[str, Any], message_idx: int) -> None:
    """Render assistant answer, table, chart, CSV download, and SQL/tool trace."""
    if msg.get("error"):
        st.warning(msg["content"])
    else:
        st.markdown(msg["content"])

    columns = msg.get("table_columns") or []
    rows = msg.get("table_rows") or []

    if rows:
        df = rows_to_dataframe(columns, rows)
        chart_info = prepare_chart_dataframe(df)

        if chart_info is not None:
            chart_df, _, _ = chart_info
            tab_table, tab_chart = st.tabs(["Table", "Chart"])
            with tab_table:
                st.dataframe(df, use_container_width=True, hide_index=True)
            with tab_chart:
                st.bar_chart(chart_df)
        else:
            st.dataframe(df, use_container_width=True, hide_index=True)

        if msg.get("truncated"):
            st.caption("Showing the first 50 rows (results are capped at 50 rows).")

        st.download_button(
            label="Download CSV",
            data=dataframe_to_csv_bytes(df),
            file_name=f"query_result_{message_idx + 1}.csv",
            mime="text/csv",
            key=f"download_csv_{message_idx}",
        )

    executed_sql = msg.get("executed_sql")
    steps = msg.get("steps") or []
    if executed_sql or steps:
        with st.expander("Executed SQL & Agent Steps", expanded=False):
            if executed_sql:
                st.markdown("**Executed SQL**")
                st.code(executed_sql, language="sql")

            if steps:
                st.markdown("**Tool Calls**")
                for step_idx, step in enumerate(steps, start=1):
                    st.markdown(f"**Step {step_idx}: `{step['tool_name']}`**")
                    st.json(
                        {
                            "arguments": step.get("arguments", {}),
                            "result": step.get("result", {}),
                        },
                        expanded=False,
                    )


def _execute_question(
    question: str,
    provider: str,
    model: str,
    api_key: str,
) -> None:
    """Append user prompt, invoke the agent, and store the structured response."""
    history = [
        {"role": m["role"], "content": m["content"]}
        for m in st.session_state.messages
        if m.get("role") in {"user", "assistant"} and isinstance(m.get("content"), str)
    ]

    st.session_state.messages.append({"role": "user", "content": question})

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Inspecting database and running SQL query..."):
            try:
                config = get_model_config(
                    provider=provider,
                    model=model,
                    api_key=api_key,
                )
                response: AgentResponse = run_agent(
                    question=question,
                    history=history,
                    model_config=config,
                )
                assistant_record: Dict[str, Any] = {
                    "role": "assistant",
                    "content": response.answer,
                    "executed_sql": response.executed_sql,
                    "table_columns": response.table_columns,
                    "table_rows": response.table_rows,
                    "truncated": response.truncated,
                    "error": response.error,
                    "steps": [
                        {
                            "tool_name": s.tool_name,
                            "arguments": s.arguments,
                            "result": s.result,
                        }
                        for s in response.steps
                    ],
                }
            except Exception:
                assistant_record = {
                    "role": "assistant",
                    "content": (
                        "Sorry, I could not complete that request right now. "
                        "Please check your API configuration or try another model."
                    ),
                    "executed_sql": None,
                    "table_columns": [],
                    "table_rows": [],
                    "truncated": False,
                    "error": "Unexpected error while running the agent.",
                    "steps": [],
                }

        msg_idx = len(st.session_state.messages)
        st.session_state.messages.append(assistant_record)
        _render_assistant_message(assistant_record, msg_idx)


def main() -> None:
    _init_session_state()
    provider, model, effective_key = _render_sidebar()

    header_col, reset_col = st.columns([5, 1])
    with header_col:
        st.title("ERP Data Analyst Assistant")
        st.caption(
            "Ask business questions in plain English about the Northwind ERP database. "
            "Queries run in strict read-only mode with full SQL transparency."
        )
    with reset_col:
        st.write("")
        st.button("New Chat", use_container_width=True, on_click=_reset_chat)

    st.markdown("**Try an example question:**")
    btn_cols = st.columns(len(EXAMPLE_QUESTIONS))
    for idx, example in enumerate(EXAMPLE_QUESTIONS):
        with btn_cols[idx]:
            if st.button(example, key=f"example_btn_{idx}", use_container_width=True):
                st.session_state.pending_question = example

    st.divider()

    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "assistant":
                _render_assistant_message(msg, idx)
            else:
                st.markdown(msg["content"])

    user_input = st.chat_input("Ask a question about orders, customers, products, or shippers...")
    question_to_run = user_input or st.session_state.pending_question
    if question_to_run:
        st.session_state.pending_question = None
        _execute_question(
            question=question_to_run,
            provider=provider,
            model=model,
            api_key=effective_key,
        )


if __name__ == "__main__":
    main()
