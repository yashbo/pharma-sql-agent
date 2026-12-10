# Pharma SQL Agent

Ask questions about US drugs in plain English and get answers you can check. The agent writes SQL over public FDA and Medicare data. Code validates the SQL and runs it read-only, and the final answer is written **only from the returned rows**. The SQL and the result table are always shown.

> "Which brands with over $1B in Medicare Part D spend in 2024 have no approved generic yet?"
> → plan → guard → run → answer, with the SQL and rows one click away.

## Why this design

Text-to-SQL assistants fail in three ways: the SQL is wrong, the SQL is unsafe, or the answer says things the data doesn't. Each stage here targets one of those:

| Stage | What happens | Guards against |
|---|---|---|
| **Plan** | One strict structured-output call returns `{intent, reasoning, sql, reply}`. A hand-written schema guide with column meanings, matching tips and few-shot examples sits in a prompt-cached system prompt. | Off-topic questions and wrong joins |
| **Guard** | `sqlglot` parses the SQL. It must be one `SELECT` / CTE over the 5 known tables, with no DML, DDL, `PRAGMA` or `ATTACH`. A `LIMIT` is added. | Prompt-injected or destructive SQL |
| **Run** | SQLite opened with `mode=ro`, plus an engine-level authorizer that only allows reads, a 5 s timeout and a 200-row cap. | Anything the guard misses, and runaway queries |
| **Repair** | If the SQL fails the guard or errors, the error goes back to the model once. | Typos in column names, dialect slips |
| **Answer** | A second, streamed call sees only the question, the SQL and the rows, and is told to use no other facts. | Hallucinated numbers |

**Models (free by default):** the LLM layer (`app/llm.py`) is pluggable. The default is Groq's free tier: `openai/gpt-oss-120b` plans with strict JSON-schema output, and `openai/gpt-oss-20b` streams the answer. Set `LLM_PROVIDER=anthropic` to use Claude instead. Per-IP and daily limits keep the demo inside the free quota.

## Data

| Table | Source | Rows |
|---|---|---|
| `products` | FDA Orange Book: every approved NDA/ANDA product | 48,990 |
| `patents` | Orange Book patent listings | 22,599 |
| `exclusivities` | Orange Book regulatory exclusivities | 2,462 |
| `partd_spend` | CMS Medicare Part D spending by drug, 2011–2024 | 46,990 |
| `paragraph_iv` | FDA Paragraph IV patent challenge list | 1,650 |

All are US government public-domain data. The raw files are in `raw/`, and `scripts/build_db.py` turns them into `data/pharma.db`. The data comes from my [Generic Entry Radar](https://github.com/yashbo/generic-entry-radar) project.

## Evaluation

`evals/questions.jsonl` holds questions with hand-checked gold SQL. `python -m evals.run_eval` runs the planner on each one and scores **execution accuracy**: the agent's rows must match the gold rows, ignoring column names and order. Each failure prints the SQL so prompt changes can be compared run to run.

## Run locally

```bash
pip install -r requirements-dev.txt
python scripts/build_db.py
cp .env.example .env            # add a free GROQ_API_KEY from console.groq.com
uvicorn app.main:app --reload   # http://localhost:8000
pytest                          # no API key needed: the LLM is faked in tests
python -m evals.run_eval        # needs a key; free on Groq
```

## Deploy

One free Render service: **New > Blueprint** on this repo (it reads `render.yaml`), then paste a free `GROQ_API_KEY` from [console.groq.com/keys](https://console.groq.com/keys). The Docker build creates the database.

## Layout

```
app/agent.py      pipeline: plan -> guard -> run -> repair -> answer
app/llm.py        providers: Groq (free, default) or Anthropic
app/sql_guard.py  static SQL checks (sqlglot)
app/db.py         read-only SQLite with authorizer, timeout, row cap
app/schema.py     schema guide + few-shot examples for the model
app/main.py       FastAPI: /api/ask streams NDJSON events
static/index.html single-page UI
evals/            gold questions + execution-accuracy runner
tests/            pytest suite (guard, db, API with a fake model)
```
