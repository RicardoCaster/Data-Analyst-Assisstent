"""CLI runner to evaluate and compare configured models on the 32-question suite."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Tuple

from eval.evaluator import (
    evaluate_model,
    format_comparison_markdown,
    load_questions,
)
from src.config import PROJECT_ROOT, get_model_config

DEFAULT_QUESTIONS_PATH = PROJECT_ROOT / "eval" / "questions.json"
DEFAULT_RESULTS_DIR = PROJECT_ROOT / "eval" / "results"


def parse_model_spec(spec: str) -> Tuple[str, str]:
    """Parse 'provider:model' into (provider, model)."""
    if ":" not in spec:
        raise ValueError(
            f"Invalid model spec '{spec}'. Expected 'provider:model', "
            "e.g. 'openrouter:meta-llama/llama-3.3-70b-instruct:free'."
        )
    provider, model = spec.split(":", 1)
    return provider.strip().lower(), model.strip()


def generate_wilson_svg(summaries: List[Dict[str, Any]], out_path: Path) -> None:
    """Render a clean SVG plot of P_succ with 95% Wilson confidence intervals."""
    width = 760
    row_height = 68
    top_pad = 65
    bottom_pad = 55
    left_pad = 280
    right_pad = 90
    plot_width = width - left_pad - right_pad
    height = top_pad + bottom_pad + max(1, len(summaries)) * row_height

    def x_pos(val: float) -> float:
        return left_pad + max(0.0, min(1.0, val)) * plot_width

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="system-ui, -apple-system, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="#ffffff" rx="8"/>',
        '<text x="24" y="34" font-size="18" font-weight="700" fill="#111827">'
        "Model Success Rate (P_succ) with 95% Wilson Intervals</text>",
    ]

    # Grid lines at 0%, 25%, 50%, 75%, 100%
    y_grid_top = top_pad - 10
    y_grid_bot = height - bottom_pad
    for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
        tx = x_pos(tick)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{y_grid_top}" x2="{tx:.1f}" y2="{y_grid_bot}" '
            'stroke="#e5e7eb" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{tx:.1f}" y="{y_grid_bot + 20}" text-anchor="middle" '
            f'font-size="12" fill="#6b7280">{int(tick * 100)}%</text>'
        )

    colors = ("#2563eb", "#059669", "#d97706", "#7c3aed")
    for idx, s in enumerate(summaries):
        cy = top_pad + idx * row_height + row_height / 2
        acc = float(s["accuracy"])
        lo, hi = [float(v) for v in s["wilson_95"]]
        color = colors[idx % len(colors)]

        x_lo, x_hi, x_pt = x_pos(lo), x_pos(hi), x_pos(acc)
        label = escape(s["model"])
        metric_txt = escape(f"{s['ratio']} ({acc * 100:.1f}%)")

        parts.append(
            f'<text x="{left_pad - 14}" y="{cy + 4:.1f}" text-anchor="end" '
            f'font-size="12" font-weight="600" fill="#1f2937">{label}</text>'
        )
        # Error bar
        parts.append(
            f'<line x1="{x_lo:.1f}" y1="{cy:.1f}" x2="{x_hi:.1f}" y2="{cy:.1f}" '
            f'stroke="{color}" stroke-width="3"/>'
        )
        for cap_x in (x_lo, x_hi):
            parts.append(
                f'<line x1="{cap_x:.1f}" y1="{cy - 7:.1f}" x2="{cap_x:.1f}" y2="{cy + 7:.1f}" '
                f'stroke="{color}" stroke-width="2.5"/>'
            )
        # Point estimate
        parts.append(
            f'<circle cx="{x_pt:.1f}" cy="{cy:.1f}" r="6" fill="{color}" '
            'stroke="#ffffff" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{width - 14}" y="{cy + 4:.1f}" text-anchor="end" '
            f'font-size="12" fill="#374151">{metric_txt}</text>'
        )

    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate one or more configured LLM models on Project 3 ERP questions."
    )
    parser.add_argument(
        "--models",
        nargs="+",
        required=True,
        help="List of provider:model specs to compare (e.g. groq:llama-3.3-70b-versatile).",
    )
    parser.add_argument(
        "--questions",
        type=Path,
        default=DEFAULT_QUESTIONS_PATH,
        help="Path to evaluation questions JSON file.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_RESULTS_DIR,
        help="Directory where JSON, Markdown, and SVG outputs will be written.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Seconds to pause between questions to respect free-tier rate limits.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional cap on number of questions (0 runs all questions).",
    )
    args = parser.parse_args()

    questions = load_questions(args.questions)
    if args.limit and args.limit > 0:
        questions = questions[: args.limit]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    run_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    all_runs: List[Dict[str, Any]] = []
    summaries: List[Dict[str, Any]] = []

    for spec in args.models:
        provider, model_name = parse_model_spec(spec)
        config = get_model_config(provider=provider, model=model_name)
        if not config.api_key:
            raise SystemExit(
                f"Missing API key for provider '{provider}'. "
                "Set it in .env before running evaluation."
            )
        print(f"Evaluating {config.label} on {len(questions)} questions...")
        outcome = evaluate_model(
            model_config=config,
            questions=questions,
            delay_seconds=args.delay,
        )
        all_runs.append(outcome)
        summaries.append(outcome["summary"])
        s = outcome["summary"]
        print(
            f"  -> {s['ratio']} | 95% Wilson: {s['wilson_95']} | "
            f"Requests: {s['total_api_requests']} (avg {s['avg_requests_per_run']}/run)"
        )

    payload = {
        "evaluated_at_utc": run_timestamp,
        "question_count": len(questions),
        "summaries": summaries,
        "runs": all_runs,
    }
    json_path = args.output_dir / "latest_eval.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# Evaluation Summary ({run_timestamp})",
        "",
        f"Questions evaluated: **{len(questions)}**",
        "",
        format_comparison_markdown(summaries),
        "",
        "### Failure Breakdown by Model",
        "",
        "| Model | no_tool_call | wrong_tool | wrong_argument | hallucinated_answer |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for s in summaries:
        fc = s["failure_counts"]
        md_lines.append(
            f"| `{s['model']}` | {fc['no_tool_call']} | {fc['wrong_tool']} | "
            f"{fc['wrong_argument']} | {fc['hallucinated_answer']} |"
        )

    md_path = args.output_dir / "latest_summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    svg_path = args.output_dir / "wilson_comparison.svg"
    generate_wilson_svg(summaries, svg_path)

    print(f"\nSaved results to:\n- {json_path}\n- {md_path}\n- {svg_path}")


if __name__ == "__main__":
    main()
