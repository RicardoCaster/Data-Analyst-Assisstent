# Data-Analyst-Assisstent

AI Data Analyst Assistant for natural-language queries over a simulated ERP database (**Northwind SQLite**). Built as **Project 3** for the *Vibe Coding* course by **Ricardo Caster and Yuval Cohen**.

## Links
- **Live Demo (Streamlit):** https://dataanalystpro.streamlit.app/
- **Project Landing Page (GitHub Pages):** https://ricardocaster.github.io/Data-Analyst-Assisstent/
- **Demo Video:** https://ricardocaster.github.io/Data-Analyst-Assisstent/#demo-video ([docs/demo.mp4](docs/demo.mp4))
- **PDF Report (2 pages):** [docs/project_report.pdf](docs/project_report.pdf)
- **Project Guidelines:** [guidelines/](guidelines/)

## Features
- Translates natural-language business questions into read-only SQLite `SELECT` queries.
- Inspects database schema before querying and self-corrects SQL errors.
- Enforces read-only access in code (`mode=ro` + statement validation rejecting `INSERT`/`UPDATE`/`DELETE`/`DROP`).
- Displays a summary, result table, CSV export, and expandable tool-call / SQL trace.
- Supports switching between configured free-tier LLM models from the sidebar.

## Installation & Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/RicardoCaster/Data-Analyst-Assisstent.git
   cd Data-Analyst-Assisstent
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   Copy `.env.example` to `.env` and add your own API key(s). Never commit `.env`.
   ```bash
   cp .env.example .env
   ```

   Required environment variables (see `.env.example` for full list):
   - `LLM_PROVIDER`: Active provider name (e.g., `openrouter`, `groq`, `google`, `nvidia`)
   - `LLM_MODEL`: Model identifier for the active provider
   - `OPENROUTER_API_KEY` / `GROQ_API_KEY` / `GOOGLE_API_KEY` / `NVIDIA_API_KEY`: API key for your chosen free-tier provider
   - `DB_PATH`: Path to the SQLite database (default: `data/northwind.db`)

5. **Run the application:**
   ```bash
   streamlit run app.py
   ```

## Evaluation & Model Comparison
Run the 32-question benchmark (`eval/questions.json`) across two or more models configured in `.env`:
```bash
python -m eval.run_eval --models google:gemini-3.1-flash-lite groq:openai/gpt-oss-120b groq:openai/gpt-oss-20b --delay 2
```
This writes full per-question results, 95% Wilson confidence intervals, failure breakdown, request counts (`M`), and `wilson_comparison.svg` to `eval/results/`.

Run unit tests:
```bash
pytest -v
```

## Data Attribution
- **Northwind SQLite3** database from [`jpwhite3/northwind-SQLite3`](https://github.com/jpwhite3/northwind-SQLite3) (MIT License), stored at `data/northwind.db`.

## Git Workflow
- Do **not** commit directly to `main`.
- Create a branch for every change (`feature/...` or `fix/...`), open a Pull Request with a description of what changed and why, and get a teammate's review before merging.
