# Evaluation Summary

Questions evaluated: **32**

| Model | c/R | 95% Wilson | Normal | Edge | Unanswerable | Total Requests (M*R) | Avg M/Run |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `groq:openai/gpt-oss-120b` | 24/32 | [0.579, 0.868] | 16/16 | 5/8 | 3/8 | 125 | 3.91 |
| `groq:openai/gpt-oss-20b` | 23/32 | [0.546, 0.844] | 15/16 | 4/8 | 4/8 | 126 | 3.94 |
| `google:gemini-3.1-flash-lite` | 31/32 | [0.843, 0.995] | 16/16 | 8/8 | 7/8 | 132 | 4.12 |

### Wilson Interval Overlap Analysis
- `groq:openai/gpt-oss-120b` vs `groq:openai/gpt-oss-20b`: Intervals **overlap** — at this sample size, the difference is not statistically decisive; choose using the weighted criteria table.
- `groq:openai/gpt-oss-120b` vs `google:gemini-3.1-flash-lite`: Intervals **overlap** — at this sample size, the difference is not statistically decisive; choose using the weighted criteria table.
- `groq:openai/gpt-oss-20b` vs `google:gemini-3.1-flash-lite`: Intervals **overlap** — at this sample size, the difference is not statistically decisive; choose using the weighted criteria table.