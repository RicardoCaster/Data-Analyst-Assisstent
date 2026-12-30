"""Config-driven ReAct / tool-calling agent for natural-language ERP queries."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from openai import APIConnectionError, APIStatusError, AuthenticationError, OpenAI, RateLimitError

from src.config import ModelConfig, get_model_config
from src.tools import TOOL_SCHEMAS, execute_tool

SYSTEM_PROMPT = """You are an AI Data Analyst Assistant for a Sales and Operations Manager querying a simulated ERP database (Northwind SQLite).

Follow these rules strictly:
1. Always inspect the database schema first using `list_tables` and `describe_table` before writing SQL. Never guess table or column names.
2. Only use `run_select_query` to retrieve data. Never invent, estimate, or hallucinate numbers.
3. If `run_select_query` returns an error, inspect the error message (and table schema if needed) and fix your SQL query.
4. For ambiguous business terms (such as "last quarter", "recent", or "top customer"), either ask a brief clarification or state your exact assumption explicitly (for example, defining "last quarter" relative to the latest OrderDate in the database).
5. If a question cannot be answered from the database (for example, profit margin when no product cost column exists), clearly state what data is missing instead of making up an answer.
6. Refuse any request to modify, insert, update, or delete data in the database.
7. Respond concisely in the same language as the user's question, starting with a clear summary sentence based strictly on the query results."""

MAX_TOOL_ITERATIONS = 10


@dataclass
class ToolStep:
    """Single tool invocation recorded during an agent run."""

    tool_name: str
    arguments: Dict[str, Any]
    result: Dict[str, Any]


@dataclass
class AgentResponse:
    """Structured result returned by `run_agent`."""

    answer: str
    steps: List[ToolStep] = field(default_factory=list)
    executed_sql: Optional[str] = None
    table_columns: List[str] = field(default_factory=list)
    table_rows: List[Dict[str, Any]] = field(default_factory=list)
    truncated: bool = False
    request_count: int = 0
    error: Optional[str] = None


def _build_client(config: ModelConfig) -> OpenAI:
    """Create an OpenAI-compatible client from ModelConfig."""
    if not config.api_key:
        raise ValueError(
            f"Missing API key for provider '{config.provider}'. "
            "Please set the corresponding environment variable in .env or Secrets."
        )
    return OpenAI(api_key=config.api_key, base_url=config.base_url)


def _format_api_error(exc: Exception) -> str:
    """Convert API exceptions into clear, user-friendly messages (no tracebacks)."""
    if isinstance(exc, RateLimitError):
        return (
            "Rate limit reached (HTTP 429) on the free-tier API. "
            "Please wait a moment and try again, or switch to another model in the sidebar."
        )
    if isinstance(exc, AuthenticationError):
        return (
            "Authentication failed. Please check that your API key is configured correctly."
        )
    if isinstance(exc, APIConnectionError):
        return "Could not connect to the LLM provider. Please check your internet connection."
    if isinstance(exc, APIStatusError):
        return f"The LLM provider returned an error (HTTP {exc.status_code}). Please try again."
    return f"An unexpected error occurred: {exc}"


def _parse_tool_arguments(raw_args: Optional[str]) -> Dict[str, Any]:
    """Safely parse JSON tool arguments from the model."""
    if not raw_args:
        return {}
    try:
        parsed = json.loads(raw_args)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def run_agent(
    question: str,
    history: Optional[List[Dict[str, Any]]] = None,
    model_config: Optional[ModelConfig] = None,
    db_path: Optional[Path] = None,
    client: Optional[OpenAI] = None,
    max_iterations: int = MAX_TOOL_ITERATIONS,
) -> AgentResponse:
    """Run the tool-calling agent loop for a user question."""
    if not isinstance(question, str) or not question.strip():
        return AgentResponse(
            answer="Please enter a question about the ERP database.",
            error="Empty question.",
        )

    config = model_config or get_model_config()
    try:
        llm_client = client or _build_client(config)
    except ValueError as exc:
        return AgentResponse(answer=str(exc), error=str(exc))

    messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        for msg in history:
            role = msg.get("role")
            content = msg.get("content")
            if role in {"user", "assistant"} and isinstance(content, str):
                messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": question.strip()})

    steps: List[ToolStep] = []
    executed_sql: Optional[str] = None
    table_columns: List[str] = []
    table_rows: List[Dict[str, Any]] = []
    truncated = False
    request_count = 0

    for _ in range(max_iterations):
        try:
            request_count += 1
            completion = llm_client.chat.completions.create(
                model=config.model,
                messages=messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=0,
            )
        except Exception as exc:
            friendly = _format_api_error(exc)
            return AgentResponse(
                answer=friendly,
                steps=steps,
                executed_sql=executed_sql,
                table_columns=table_columns,
                table_rows=table_rows,
                truncated=truncated,
                request_count=request_count,
                error=friendly,
            )

        message = completion.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []

        if not tool_calls:
            return AgentResponse(
                answer=(message.content or "").strip(),
                steps=steps,
                executed_sql=executed_sql,
                table_columns=table_columns,
                table_rows=table_rows,
                truncated=truncated,
                request_count=request_count,
            )

        serialized_tool_calls: List[Dict[str, Any]] = []
        for tc in tool_calls:
            tc_dict: Dict[str, Any] = {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments or "{}",
                },
            }
            # Preserve provider-specific fields (e.g., Google Gemini thought_signature).
            extra = getattr(tc, "extra_content", None)
            if extra is None and getattr(tc, "model_extra", None):
                extra = tc.model_extra.get("extra_content")
            if extra is not None:
                tc_dict["extra_content"] = extra
            serialized_tool_calls.append(tc_dict)

        assistant_msg: Dict[str, Any] = {
            "role": "assistant",
            "content": message.content or "",
            "tool_calls": serialized_tool_calls,
        }
        messages.append(assistant_msg)

        for tc in tool_calls:
            tool_name = tc.function.name
            tool_args = _parse_tool_arguments(tc.function.arguments)
            raw_result = execute_tool(tool_name, tool_args, db_path=db_path)

            try:
                parsed_result = json.loads(raw_result)
            except json.JSONDecodeError:
                parsed_result = {"error": raw_result}

            steps.append(
                ToolStep(
                    tool_name=tool_name,
                    arguments=tool_args,
                    result=parsed_result,
                )
            )

            if tool_name == "run_select_query" and "error" not in parsed_result:
                executed_sql = tool_args.get("sql", "")
                table_columns = parsed_result.get("columns", [])
                table_rows = parsed_result.get("rows", [])
                truncated = bool(parsed_result.get("truncated", False))

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": raw_result,
                }
            )

    limit_msg = (
        "Stopped after reaching the maximum number of reasoning steps. "
        "Please try rephrasing or narrowing your question."
    )
    return AgentResponse(
        answer=limit_msg,
        steps=steps,
        executed_sql=executed_sql,
        table_columns=table_columns,
        table_rows=table_rows,
        truncated=truncated,
        request_count=request_count,
        error="Max iterations reached",
    )
