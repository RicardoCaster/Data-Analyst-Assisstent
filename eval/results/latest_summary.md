# Evaluation Summary (2026-12-23T15:25:06Z)

Questions evaluated: **32**

| Model | c/R | 95% Wilson | Normal | Edge | Unanswerable | Total Requests (M*R) | Avg M/Run |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `openrouter:google/gemma-4-31b-it:free` | 0/32 | [0.000, 0.107] | 0/16 | 0/8 | 0/8 | 33 | 1.03 |
| `groq:openai/gpt-oss-120b` | 21/32 | [0.483, 0.796] | 16/16 | 5/8 | 0/8 | 111 | 3.47 |

### Wilson Interval Overlap Analysis
- `openrouter:google/gemma-4-31b-it:free` vs `groq:openai/gpt-oss-120b`: Intervals **do not overlap** — clear performance separation between the two models.

### Failure Breakdown by Model

| Model | no_tool_call | wrong_tool | wrong_argument | hallucinated_answer |
| :--- | :---: | :---: | :---: | :---: |
| `openrouter:google/gemma-4-31b-it:free` | 24 | 0 | 0 | 8 |
| `groq:openai/gpt-oss-120b` | 3 | 0 | 0 | 8 |
