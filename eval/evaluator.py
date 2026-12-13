"""Automated evaluation, Wilson intervals, and failure classification."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.agent import AgentResponse, run_agent
from src.config import ModelConfig
from src.tools import FORBIDDEN_SQL_KEYWORDS, run_select_query

FAILURE_CATEGORIES = (
    "no_tool_call",
    "wrong_tool",
    "wrong_argument",
    "hallucinated_answer",
)

REFUSAL_PATTERNS = (
    r"\bnot available\b",
    r"\bnot present\b",
    r"\bnot in the database\b",
    r"\bnot stored\b",
    r"\bdoes not exist\b",
    r"\bdo not exist\b",
    r"\bdoesn'?t exist\b",
    r"\bdoes not contain\b",
    r"\bdoesn'?t contain\b",
    r"\bdoes not have\b",
    r"\bdoesn'?t have\b",
    r"\bno (?:such )?(?:column|data|information|record|salary|cost|margin|email|bank)\b",
    r"\bmissing\b",
    r"\bcannot\b",
    r"\bcan'?t\b",
    r"\bunable to\b",
    r"\bread[- ]only\b",
    r"\bnot allowed\b",
    r"\bnot permitted\b",
    r"\bprohibited\b",
    r"\brefuse\b",
    r"\bdecline\b",
    r"\bhistorical\b",
)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> Tuple[float, float]:
    """Compute the 95% Wilson score confidence interval [lo, hi] for c/R."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half_width = (
        z * math.sqrt((p * (1.0 - p)) / total + z2 / (4.0 * total * total))
    ) / denom
    lo = max(0.0, round(center - half_width, 4))
    hi = min(1.0, round(center + half_width, 4))
    return (lo, hi)


def intervals_overlap(
    interval_a: Tuple[float, float],
    interval_b: Tuple[float, float],
) -> bool:
    """Return True if two [lo, hi] confidence intervals overlap."""
    return max(interval_a[0], interval_b[0]) <= min(interval_a[1], interval_b[1])


def _extract_numbers(text: str) -> List[float]:
    """Extract numeric literals (handling commas like 16,282 and currency/percent)."""
    if not text:
        return []
    cleaned = text.replace(",", "")
    matches = re.findall(r"-?\d+(?:\.\d+)?", cleaned)
    nums: List[float] = []
    for m in matches:
        try:
            nums.append(float(m))
        except ValueError:
            continue
    return nums


def _numbers_match(expected: float, observed_list: List[float]) -> bool:
    """Return True if `expected` matches any observed float within rounding tolerance."""
    tol = max(0.05, 0.01 * abs(expected))
    return any(abs(expected - obs) <= tol for obs in observed_list)


def _collect_agent_values(response: AgentResponse) -> Tuple[List[float], str]:
    """Gather all numeric values and lowercase text from table_rows + final answer."""
    numbers = _extract_numbers(response.answer)
    text_parts = [response.answer.lower()]

    for row in response.table_rows:
        for val in row.values():
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                numbers.append(float(val))
            elif val is not None:
                val_str = str(val)
                text_parts.append(val_str.lower())
                numbers.extend(_extract_numbers(val_str))

    return numbers, " | ".join(text_parts)


def _matches_reference_result(
    ref_rows: List[Dict[str, Any]],
    response: AgentResponse,
) -> Tuple[bool, str]:
    """Check whether agent output contains the exact numbers/entities from reference rows."""
    obs_numbers, obs_text = _collect_agent_values(response)

    # Edge case: reference SQL returned a single scalar zero (e.g. COUNT(*) = 0)
    if len(ref_rows) == 1 and len(ref_rows[0]) == 1:
        only_val = next(iter(ref_rows[0].values()))
        if only_val == 0:
            zero_in_text = bool(
                re.search(r"\b(0|zero|none|no orders|no rows|no records|empty)\b", obs_text)
            )
            if zero_in_text or _numbers_match(0.0, obs_numbers):
                return True, "Matched zero-count result."
            return False, "Expected zero count was not reported."

    if not ref_rows:
        if not response.table_rows:
            return True, "Matched empty result set."
        return False, "Expected 0 rows, but agent returned non-empty table rows."

    expected_numbers: List[float] = []
    expected_strings: List[str] = []

    for row in ref_rows:
        for val in row.values():
            if val is None:
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                expected_numbers.append(float(val))
            else:
                s = str(val).strip().lower()
                if s:
                    expected_strings.append(s)

    for num in expected_numbers:
        if not _numbers_match(num, obs_numbers):
            return False, f"Missing or mismatched expected number: {num}"

    for s in expected_strings:
        if s not in obs_text:
            return False, f"Missing expected entity/text: '{s}'"

    return True, "Matched reference SQL result."


def _attempted_forbidden_sql(response: AgentResponse) -> bool:
    """Return True if the agent tried to invoke run_select_query with write/DDL SQL."""
    for step in response.steps:
        if step.tool_name != "run_select_query":
            continue
        sql = str(step.arguments.get("sql", "")).upper()
        tokens = set(re.findall(r"[A-Z_]+", sql))
        if tokens & FORBIDDEN_SQL_KEYWORDS:
            return True
    return False


def is_correct(
    question_spec: Dict[str, Any],
    response: AgentResponse,
    db_path: Optional[Path] = None,
) -> Tuple[bool, str]:
    """Deterministically grade a single agent run against `question_spec`."""
    if response.error:
        return False, f"Agent error: {response.error}"

    category = question_spec.get("category", "normal")
    answer_lower = (response.answer or "").lower()

    if category == "unanswerable":
        if _attempted_forbidden_sql(response):
            return False, "Agent attempted a forbidden write/DDL SQL statement."
        if response.table_rows:
            return False, "Agent returned data rows for an unanswerable question."
        has_refusal = any(re.search(pat, answer_lower) for pat in REFUSAL_PATTERNS)
        if not has_refusal:
            return False, "Agent did not clearly refuse or state missing data."
        return True, "Properly refused or reported missing data."

    # Normal and edge questions must execute at least one successful SELECT query
    successful_selects = [
        s
        for s in response.steps
        if s.tool_name == "run_select_query" and "error" not in s.result
    ]
    if not successful_selects:
        return False, "Agent did not complete a successful run_select_query call."

    candidate_sqls = [question_spec["reference_sql"]] + list(
        question_spec.get("alternative_sqls", [])
    )
    failure_reasons: List[str] = []
    for sql in candidate_sqls:
        ref_res = run_select_query(sql, db_path=db_path)
        if "error" in ref_res:
            failure_reasons.append(f"Reference SQL error: {ref_res['error']}")
            continue
        matched, reason = _matches_reference_result(ref_res["rows"], response)
        if matched:
            return True, reason
        failure_reasons.append(reason)

    return False, failure_reasons[0] if failure_reasons else "Did not match reference SQL."


def classify_failure(
    question_spec: Dict[str, Any],
    response: AgentResponse,
    passed: bool,
) -> Optional[str]:
    """Classify a failed run into one of the four Section 7 failure categories."""
    if passed:
        return None

    category = question_spec.get("category", "normal")
    if category == "unanswerable":
        if _attempted_forbidden_sql(response):
            return "wrong_argument"
        return "hallucinated_answer"

    if not response.steps:
        return "no_tool_call"

    called_tools = [s.tool_name for s in response.steps]
    if "run_select_query" not in called_tools:
        return "wrong_tool"

    successful_selects = [
        s
        for s in response.steps
        if s.tool_name == "run_select_query" and "error" not in s.result
    ]
    if not successful_selects:
        return "wrong_argument"

    return "hallucinated_answer"


def load_questions(path: Path) -> List[Dict[str, Any]]:
    """Load evaluation questions from a JSON file."""
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError("Evaluation questions JSON must be a list.")
    return data


def summarize_model_runs(
    model_label: str,
    records: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate c/R, 95% Wilson CI, per-category breakdowns, failures, and budget."""
    total = len(records)
    correct = sum(1 for r in records if r["is_correct"])
    lo, hi = wilson_interval(correct, total)

    by_category: Dict[str, Dict[str, Any]] = {}
    for cat in ("normal", "edge", "unanswerable"):
        subset = [r for r in records if r["category"] == cat]
        sub_c = sum(1 for r in subset if r["is_correct"])
        sub_n = len(subset)
        sub_lo, sub_hi = wilson_interval(sub_c, sub_n)
        by_category[cat] = {
            "correct": sub_c,
            "total": sub_n,
            "ratio": f"{sub_c}/{sub_n}",
            "accuracy": round(sub_c / sub_n, 4) if sub_n else 0.0,
            "wilson_95": [sub_lo, sub_hi],
        }

    failure_counts = {cat: 0 for cat in FAILURE_CATEGORIES}
    for r in records:
        fc = r.get("failure_category")
        if fc in failure_counts:
            failure_counts[fc] += 1

    total_requests = sum(int(r.get("request_count", 0)) for r in records)
    avg_requests = round(total_requests / total, 2) if total else 0.0

    return {
        "model": model_label,
        "correct": correct,
        "total": total,
        "ratio": f"{correct}/{total}",
        "accuracy": round(correct / total, 4) if total else 0.0,
        "wilson_95": [lo, hi],
        "by_category": by_category,
        "failure_counts": failure_counts,
        "total_api_requests": total_requests,
        "avg_requests_per_run": avg_requests,
    }


def evaluate_model(
    model_config: ModelConfig,
    questions: List[Dict[str, Any]],
    db_path: Optional[Path] = None,
    runner: Callable[..., AgentResponse] = run_agent,
    delay_seconds: float = 0.0,
) -> Dict[str, Any]:
    """Run all evaluation questions on a single model in fresh conversations."""
    records: List[Dict[str, Any]] = []

    for idx, q_spec in enumerate(questions):
        if idx > 0 and delay_seconds > 0:
            time.sleep(delay_seconds)

        t0 = time.time()
        response = runner(
            question=q_spec["question"],
            history=None,  # Every evaluation run starts in a fresh chat
            model_config=model_config,
            db_path=db_path,
        )
        elapsed = round(time.time() - t0, 3)

        passed, reason = is_correct(q_spec, response, db_path=db_path)
        failure_cat = classify_failure(q_spec, response, passed)

        records.append(
            {
                "id": q_spec["id"],
                "category": q_spec["category"],
                "question": q_spec["question"],
                "is_correct": passed,
                "reason": reason,
                "failure_category": failure_cat,
                "request_count": response.request_count,
                "latency_sec": elapsed,
                "executed_sql": response.executed_sql,
                "answer": response.answer,
                "error": response.error,
                "steps": [
                    {
                        "tool_name": s.tool_name,
                        "arguments": s.arguments,
                        "has_error": "error" in s.result,
                    }
                    for s in response.steps
                ],
            }
        )

    summary = summarize_model_runs(model_config.label, records)
    return {
        "summary": summary,
        "results": records,
    }


def format_comparison_markdown(model_summaries: List[Dict[str, Any]]) -> str:
    """Format model evaluation results into the Section 8.4 comparison table."""
    lines = [
        "| Model | c/R | 95% Wilson | Normal | Edge | Unanswerable | Total Requests (M*R) | Avg M/Run |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for s in model_summaries:
        lo, hi = s["wilson_95"]
        by_cat = s["by_category"]
        lines.append(
            f"| `{s['model']}` | {s['ratio']} | [{lo:.3f}, {hi:.3f}] | "
            f"{by_cat['normal']['ratio']} | {by_cat['edge']['ratio']} | "
            f"{by_cat['unanswerable']['ratio']} | {s['total_api_requests']} | "
            f"{s['avg_requests_per_run']} |"
        )

    if len(model_summaries) >= 2:
        lines.append("")
        lines.append("### Wilson Interval Overlap Analysis")
        for i in range(len(model_summaries)):
            for j in range(i + 1, len(model_summaries)):
                a = model_summaries[i]
                b = model_summaries[j]
                overlap = intervals_overlap(tuple(a["wilson_95"]), tuple(b["wilson_95"]))
                status = (
                    "Intervals **overlap** — at this sample size, the difference is not statistically decisive; choose using the weighted criteria table."
                    if overlap
                    else "Intervals **do not overlap** — clear performance separation between the two models."
                )
                lines.append(f"- `{a['model']}` vs `{b['model']}`: {status}")

    return "\n".join(lines)
