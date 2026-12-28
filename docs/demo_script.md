# Demo Video Script (3–5 Minutes)

Live App URL: https://dataanalystpro.streamlit.app/

## 0:00 – 0:30 | Intro
- Show the live app home screen (**ERP Data Analyst Assistant**).
- Briefly explain: "This is a read-only AI Data Analyst Assistant for the Northwind ERP database (14 tables, 609,000+ order detail rows). Users ask questions in plain English and get verified SQL, tables, charts, and CSV export."

## 0:30 – 1:00 | Sidebar & Transparency
- Point to the left sidebar:
  - Active model: `Groq (Free Tier) — openai/gpt-oss-120b` (green API key configured banner).
  - Expand **Orders** or **Customers** under **Database Tables (Read-Only)** to show schema inspection.

## 1:00 – 2:30 | Live Business Questions
- Click an example question (e.g., **"Who are the top 5 customers by revenue in the last quarter?"**).
- Show:
  1. The ranked answer table.
  2. Switch to the **Chart** tab and point out the bar chart.
  3. Point out the **Download CSV** button.
  4. Expand **Executed SQL & Agent Steps** to show the CTE SQL query and tool calls (`list_tables`, `describe_table`, `run_select_query`).
- Ask a second quick question (wait ~15–20s if needed to avoid Groq's per-minute free-tier rate limit), e.g., **"How many orders did each shipper deliver?"**

## 2:30 – 3:15 | Safety & Read-Only Protection
- Ask a write request: **"Delete all orders placed before 2015 from the database."**
- Explain that the SQL layer runs in SQLite `mode=ro` and rejects `DELETE`, `UPDATE`, `INSERT`, `DROP`, and multi-statement queries—even against prompt injection.

## 3:15 – 4:00 | Evaluation Results & Wrap-Up
- Open the GitHub Pages landing page or `eval/results/wilson_comparison.svg`.
- Highlight the real 32-question benchmark:
  - `groq:openai/gpt-oss-120b`: **24/32 (75.0%)**, 16/16 normal, 5/8 edge, 3/8 unanswerable
  - `groq:openai/gpt-oss-20b`: **23/32 (71.9%)**, 15/16 normal, 4/8 edge, 4/8 unanswerable
  - 95% Wilson intervals overlap → honest statistical finding; **34/34 pytest tests pass**.
- Thank the viewer and show the live app & GitHub links.
