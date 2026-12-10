"""Text-to-SQL pipeline: route + write SQL -> guard -> run -> repair once -> grounded answer.

The model never sees the database directly. It writes one SELECT statement, code checks
and runs it read-only, and the final answer is written only from the returned rows.
"""

import json
import os
from collections.abc import AsyncIterator
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from .db import QueryError, QueryResult, run_query
from .schema import FEW_SHOT, SCHEMA_DOC
from .sql_guard import UnsafeSQL, check_sql

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
ANSWER_ROWS = 50  # rows shown to the model when writing the answer


class Plan(BaseModel):
    intent: Literal["data_question", "schema_question", "out_of_scope"] = Field(
        description="data_question: answerable with SQL over the tables. schema_question: about what data exists. out_of_scope: anything else."
    )
    reasoning: str = Field(description="One or two sentences: which tables, joins and filters answer the question.")
    sql: str = Field(description="One SQLite SELECT statement for data_question, otherwise an empty string.")
    reply: str = Field(description="For schema_question or out_of_scope, a short reply to the user; otherwise empty.")


_examples = "\n\n".join(f"Q: {e['question']}\nSQL: {e['sql']}" for e in FEW_SHOT)

PLANNER_SYSTEM = [
    {
        "type": "text",
        "text": (
            "You turn questions about US drug data into one SQLite SELECT query.\n"
            "Rules:\n"
            "- Use only the tables and columns in the schema. Never write to the database.\n"
            "- Prefer explicit column lists, readable aliases, and ORDER BY for ranked questions.\n"
            "- Add LIMIT 50 or less unless the user asks for everything.\n"
            "- Match names case-insensitively (UPPER(...) or LIKE) since users type mixed case.\n"
            "- If the question is ambiguous, pick the most common reading and say so in reasoning.\n"
            "- Questions about anything other than this data are out_of_scope: reply politely and suggest an example question.\n\n"
            f"<schema>\n{SCHEMA_DOC}</schema>\n\n<examples>\n{_examples}\n</examples>"
        ),
        "cache_control": {"type": "ephemeral"},
    }
]

ANSWER_SYSTEM = (
    "You explain SQL query results about US drug data to a non-technical user. "
    "Use only facts present in the result rows; never add numbers, dates or drug facts that are not in them. "
    "Format money as $X.XB / $X.XM, keep it under 120 words, and lead with the direct answer. "
    "If the result is empty, say no matching records were found and suggest how to rephrase. "
    "If the rows were truncated, say the answer covers the first rows only."
)

_client: anthropic.AsyncAnthropic | None = None


def get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic()
    return _client


async def make_plan(question: str, previous: dict | None = None, feedback: str | None = None) -> Plan:
    content = ""
    if previous:
        content += f"Previous question: {previous.get('question', '')}\nPrevious SQL: {previous.get('sql', '')}\n\n"
    content += f"Question: {question}"
    if feedback:
        content += f"\n\nYour previous SQL failed: {feedback}\nFix it and return a corrected plan."
    response = await get_client().beta.messages.parse(
        model=MODEL,
        max_tokens=4096,
        system=PLANNER_SYSTEM,
        messages=[{"role": "user", "content": content}],
        output_format=Plan,
        output_config={"effort": "low"},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        return Plan(intent="out_of_scope", reasoning="", sql="", reply="Sorry, I can't help with that question.")
    return response.parsed_output


def _guarded_run(sql: str) -> tuple[str, QueryResult]:
    safe_sql = check_sql(sql)
    return safe_sql, run_query(safe_sql)


async def ask(question: str, previous: dict | None = None) -> AsyncIterator[dict]:
    """Yield pipeline events: plan, result, answer (deltas), error, done."""
    plan = await make_plan(question, previous)
    yield {"type": "plan", "intent": plan.intent, "reasoning": plan.reasoning, "sql": plan.sql}

    if plan.intent != "data_question" or not plan.sql.strip():
        yield {"type": "answer", "text": plan.reply or "Try asking about drugs, patents, generics or Medicare spend."}
        yield {"type": "done"}
        return

    try:
        sql, result = _guarded_run(plan.sql)
    except (UnsafeSQL, QueryError) as first_error:
        yield {"type": "repair", "error": str(first_error)}
        plan = await make_plan(question, previous, feedback=f"{first_error}\nSQL was: {plan.sql}")
        yield {"type": "plan", "intent": plan.intent, "reasoning": plan.reasoning, "sql": plan.sql}
        try:
            sql, result = _guarded_run(plan.sql)
        except (UnsafeSQL, QueryError) as e:
            yield {"type": "error", "message": f"I couldn't build a working query for that ({e}). Try rephrasing."}
            yield {"type": "done"}
            return

    yield {
        "type": "result",
        "sql": sql,
        "columns": result.columns,
        "rows": result.rows,
        "truncated": result.truncated,
        "elapsed_ms": result.elapsed_ms,
    }

    rows_for_model = [dict(zip(result.columns, r)) for r in result.rows[:ANSWER_ROWS]]
    prompt = (
        f"Question: {question}\n\nSQL:\n{sql}\n\n"
        f"Result ({len(result.rows)} rows{', truncated' if result.truncated or len(result.rows) > ANSWER_ROWS else ''}):\n"
        f"{json.dumps(rows_for_model, default=str)}"
    )
    async with get_client().beta.messages.stream(
        model=MODEL,
        max_tokens=1024,
        system=ANSWER_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low"},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    ) as stream:
        async for text in stream.text_stream:
            yield {"type": "answer", "text": text}
    yield {"type": "done"}
