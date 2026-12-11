# Project Instructions — AI Data Analyst Assistant (Project 3)

## Overview
This repository implements **Project 3: Natural Language Queries over a Simulated ERP Database (Northwind SQLite)** for the *Vibe Coding* course.
The agent translates natural-language business questions from a Sales/Operations Manager into read-only `SELECT` SQL queries, executes them deterministically, and explains the results.

## Core Architecture & Rules
1. **3 Deterministic Tools (JSON-returning):**
   - `list_tables()` -> returns all table names in the database.
   - `describe_table(table)` -> returns columns, data types, and 3 sample rows.
   - `run_select_query(sql)` -> executes a `SELECT` query (capped at 50 rows) and returns rows or `{"error": "..."}` without crashing.
2. **Security & Read-Only Enforcement (Code-level, NOT prompt-only):**
   - Always open SQLite in read-only mode (`sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)`).
   - Reject any query containing `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `REPLACE`, `TRUNCATE`, `ATTACH`, or multi-statement SQL in code before execution.
3. **Agent Behavior:**
   - Always inspect table schemas (`list_tables` / `describe_table`) before writing SQL; never guess column names.
   - Self-correct SQL queries if `run_select_query` returns an error.
   - Clarify or explicitly state assumptions for ambiguous terms (e.g., "last quarter" relative to the latest order date in the database).
   - Never fabricate numbers when information is not in the database; explain what is missing.
   - Refuse requests to modify or delete data.
4. **Configuration & Secrets:**
   - Provider, model name, and API key must be loaded from environment variables / config so switching models is a configuration change, not a code change.
   - Never commit `.env` or any API keys. `.env` must remain in `.gitignore`.
5. **UI Requirements (Streamlit):**
   - Chat input + "New Chat" reset button.
   - 3-5 example question buttons.
   - Expandable section showing agent tool steps (`SQL שהורץ` / executed SQL and tool calls).
   - Results rendered as a table with a CSV download button.
   - Sidebar showing available database tables and a model selector.
   - Loading spinner and user-friendly error/429 rate-limit messages (never expose raw tracebacks).
   - Consistent single language throughout the UI.

## Git Workflow Rules
- **Never commit directly to `main`.**
- Every change must be made on a dedicated branch (e.g., `feature/project-setup`, `feature/sql-tools`, `fix/query-validation`).
- Every branch merges into `main` via a Pull Request with a clear description (what changed and why) and peer review approval.
- Use meaningful commit messages (avoid vague messages like `update` or `fix`).
