"""Execution-accuracy eval: does the agent's SQL return the same rows as the gold SQL?

Rows are compared as sets of value-multisets (column names and column order are ignored,
numbers rounded), which is the usual text-to-SQL execution-match metric.

Run: GROQ_API_KEY=... python -m evals.run_eval   (free tier; runs sequentially to stay under rate limits)
"""

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from app.agent import make_plan
from app.db import QueryError, run_query
from app.sql_guard import UnsafeSQL, check_sql

HERE = Path(__file__).resolve().parent


def norm(value):
    if isinstance(value, float):
        return round(value, 2)
    return str(value).strip().upper() if value is not None else None


def signature(rows) -> Counter:
    return Counter(frozenset(Counter(norm(v) for v in row).items()) for row in rows)


async def evaluate(case: dict) -> dict:
    gold = run_query(case["gold_sql"]).rows
    plan = await make_plan(case["question"])
    try:
        sql = check_sql(plan.sql)
        got = run_query(sql).rows
        ok = signature(got) == signature(gold)
        return {"id": case["id"], "pass": ok, "sql": sql}
    except (UnsafeSQL, QueryError) as e:
        return {"id": case["id"], "pass": False, "sql": plan.sql, "error": str(e)}


async def main() -> int:
    cases = [json.loads(line) for line in (HERE / "questions.jsonl").read_text().splitlines() if line.strip()]
    results = [await evaluate(c) for c in cases]
    for r in results:
        print(("PASS " if r["pass"] else "FAIL ") + r["id"] + ("" if r["pass"] else f"\n     {r.get('error') or r['sql']}"))
    passed = sum(r["pass"] for r in results)
    print(f"\nexecution accuracy: {passed}/{len(results)}")
    (HERE / "last_run.json").write_text(json.dumps(results, indent=2))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
