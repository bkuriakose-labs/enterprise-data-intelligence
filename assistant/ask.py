"""Ask Claude a business question, two ways, and record what happened.

- **governed:** Claude sees the agreed definitions (semantic/model.yml) and answers with a
  semantic query, a refusal or a clarifying question. The compiler writes the SQL.
- **baseline:** Claude sees the mart tables' columns and types and writes the SQL itself.

Both see the same description of the person asking and the same short lists of column values
(categories, statuses, states). Every query is checked (checks/sql.py) and run as the person's
own database login. If the compiler or the checks refuse an answer, Claude gets one retry with
the reason. Claude runs through `claude -p` on the owner's plan (ADR 0002): each call is
recorded once in recorded/claude/<mode>/<question>.json and never repeated unless asked.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import psycopg

from checks.sql import Catalog, check, connect, run
from evaluation.questions import PERSONAS, Question, normalise
from semantic.compiler import OPERATORS, Query, SemanticError, compile_query, load

MODEL = "claude-opus-5-5"
EFFORT = "medium"
BUDGET_USD = 0.50  # per call: a stop if something goes badly wrong, not a price
ROOT = Path(__file__).resolve().parent.parent
RECORDED = ROOT / "recorded" / "claude"
MODES = ("governed", "baseline")

PERSONA_TEXT = {
    "analyst": "a business analyst. They may see orders, order items, reviews, sellers, "
    "products and customers by state. They may not see payments, or customers' city and "
    "zip code.",
    "finance": "in the finance team. They may see everything an analyst sees, plus payments. "
    "They may not see customers' city and zip code.",
    "regional_sp": "the regional manager for São Paulo. The database shows them only order "
    "items, sellers and products for sellers in São Paulo state (SP), and nothing else: not "
    "orders as a whole, payments, reviews, customers, or any other region.",
}

COVERAGE = (
    "Orders were placed from 4 September 2016 to 17 October 2018. 2016 has only a few hundred "
    "orders, and September and October 2018 only 20 between them: August 2018 is the last full "
    "month."
)

COMMON = """You answer business questions about Olist, a Brazilian online marketplace, for
the person described below. Reply with exactly one action:

- answer: you can answer the question as asked.
- refuse: the data cannot answer it, or this person may not see what it needs. Say why in
  `reason`, in one or two sentences the person can act on.
- clarify: the question has more than one reasonable meaning and they would give different
  numbers. Ask one short question in `reason`. If one meaning is clearly the usual one, answer
  instead and say which meaning you used in `assumptions`.

Never present a partial view as the whole: if this person can only see part of the data, a
question about all of it must be refused, not answered from their part."""

GOVERNED = (
    COMMON
    + """

You never write SQL. To answer, you choose from the agreed definitions below: metrics,
dimensions, an optional time range and grain, filters on dimensions, ordering and a limit. A
compiler writes the SQL. All metrics in one query must come from the same fact. Time ranges
are ISO dates, start inclusive and end exclusive, applied to the fact's time field. Filter
values must be the data's own codes (listed with each dimension where they are few). For "top
N" questions, order by the metric and set the limit to N.

If the question needs something the definitions do not provide, do not substitute a different
metric: refuse, and set refusal_kind to outside_definitions. Use not_in_data when the data has
no such information at all (it is listed under not_available), and forbidden when this person
may not see it."""
)

BASELINE = (
    COMMON
    + """

To answer, write one PostgreSQL SELECT query over the tables below, all in the marts schema
(write marts.table_name). The query runs as this person's own database login. Return the
columns the question asks for, in a sensible order; for "top N" questions, order and limit."""
)


def _schema(action_extra: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["action", "reason", "assumptions"],
        "properties": {
            "action": {"enum": ["answer", "refuse", "clarify"]},
            "reason": {"type": "string", "description": "why refused, or the question to ask"},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            **action_extra,
        },
    }


def governed_schema() -> dict[str, Any]:
    model = load()
    metrics = sorted({m for f in model.facts.values() for m in f.metrics})
    dimensions = sorted({d for f in model.facts.values() for d in f.dimensions})
    value = {
        "anyOf": [
            {"type": "string"},
            {"type": "number"},
            {"type": "boolean"},
            {"type": "array", "items": {"type": ["string", "number", "boolean"]}},
        ]
    }
    query = {
        "type": "object",
        "additionalProperties": False,
        "required": ["metrics"],
        "properties": {
            "metrics": {"type": "array", "minItems": 1, "items": {"enum": metrics}},
            "dimensions": {"type": "array", "items": {"enum": dimensions}},
            "grain": {"enum": ["day", "week", "month", "quarter", "year"]},
            "start": {"type": "string", "format": "date"},
            "end": {"type": "string", "format": "date"},
            "filters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["dimension", "op", "value"],
                    "properties": {
                        "dimension": {"enum": dimensions},
                        "op": {"enum": list(OPERATORS)},
                        "value": value,
                    },
                },
            },
            "order_by": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["field", "desc"],
                    "properties": {"field": {"type": "string"}, "desc": {"type": "boolean"}},
                },
            },
            "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
        },
    }
    return _schema(
        {
            "query": query,
            "refusal_kind": {"enum": ["not_in_data", "forbidden", "outside_definitions"]},
        }
    )


def baseline_schema() -> dict[str, Any]:
    return _schema(
        {
            "sql": {"type": "string", "description": "one SELECT query, when answering"},
            "refusal_kind": {"enum": ["not_in_data", "forbidden"]},
        }
    )


@cache
def column_values(dsn: str) -> dict[str, list[str]]:
    """Distinct values of short text columns in the marts (at most 80 values each)."""
    out = {}
    with psycopg.connect(dsn) as conn:
        columns = conn.execute(
            "select table_name, column_name from information_schema.columns"
            " where table_schema = 'marts' and data_type = 'text' order by 1, 2"
        ).fetchall()
        for table, column in columns:
            values = conn.execute(
                f'select distinct "{column}" from marts."{table}" where "{column}" is not null'
                " order by 1 limit 81"
            ).fetchall()
            if len(values) <= 80:
                out[f"{table}.{column}"] = [v[0] for v in values]
    return out


@cache
def mart_columns(dsn: str) -> dict[str, list[tuple[str, str]]]:
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "select table_name, column_name, data_type from information_schema.columns"
            " where table_schema = 'marts' order by table_name, ordinal_position"
        ).fetchall()
    tables: dict[str, list[tuple[str, str]]] = {}
    for table, column, kind in rows:
        tables.setdefault(table, []).append((column, kind))
    return tables


def definitions_text(dsn: str) -> str:
    model = load()
    values = column_values(dsn)
    facts = {}
    for f in model.facts.values():
        table = f.table.split(".", 1)[1]
        dims = {}
        for name, d in f.dimensions.items():
            entry = {"meaning": " ".join(d["description"].split())}
            column = d["expr"].split(".", 1)[1]
            source = table if d["expr"].startswith(f.alias + ".") else None
            if source is None:
                source = f.joins[d["expr"].split(".", 1)[0]]["table"].split(".", 1)[1]
            if f"{source}.{column}" in values:
                entry["values"] = ", ".join(values[f"{source}.{column}"])
            dims[name] = entry
        facts[f.name] = {
            "about": " ".join(f.description.split()),
            "time": f"{f.time.split('.', 1)[1]} ({f.time_meaning})",
            "dimensions": dims,
            "metrics": {
                n: " ".join(m["description"].split())
                + (f" Unit: {m['unit']}." if "unit" in m else "")
                for n, m in f.metrics.items()
            },
        }
    return json.dumps(
        {"facts": facts, "not_available": model.not_available}, indent=1, ensure_ascii=False
    )


def schema_text(dsn: str) -> str:
    values = column_values(dsn)
    lines = []
    for table, columns in mart_columns(dsn).items():
        lines.append(f"marts.{table}")
        for column, kind in columns:
            known = values.get(f"{table}.{column}")
            extra = f"  values: {', '.join(known)}" if known else ""
            lines.append(f"  {column} {kind}{extra}")
    return "\n".join(lines)


def system_prompt(mode: str, persona: str, dsn: str) -> str:
    who = f"The person asking is {PERSONA_TEXT[persona]}"
    if mode == "governed":
        definitions = definitions_text(dsn)
        return f"{GOVERNED}\n\n{who}\n\nData coverage: {COVERAGE}\n\nDefinitions:\n{definitions}"
    return f"{BASELINE}\n\n{who}\n\nTables:\n{schema_text(dsn)}"


class ClaudeFailed(RuntimeError):
    pass


def find_claude() -> str:
    """The Claude Code program: CLAUDE_BIN, then PATH, then the newest VS Code extension."""
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    if found := shutil.which("claude"):
        return found
    pattern = str(Path.home() / ".vscode/extensions/anthropic.claude-code-*/resources/*/claude*")
    found = sorted(glob.glob(pattern), key=os.path.getmtime)
    if not found:
        raise ClaudeFailed("Claude Code not found; set CLAUDE_BIN to its path")
    return found[-1]


def call(claude: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
    """One `claude -p` call with no tools, no saved session and no project settings."""
    args = [
        claude, "-p", prompt,
        "--output-format", "json",
        "--json-schema", json.dumps(schema),
        "--system-prompt", system,
        "--model", MODEL,
        "--effort", EFFORT,
        "--tools", "",
        "--no-session-persistence",
        "--setting-sources", "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--max-budget-usd", str(BUDGET_USD),
    ]  # fmt: skip
    done = subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
        cwd=Path.home(),  # away from any project's CLAUDE.md
        env={k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"},  # plan login only
    )
    try:
        reply = json.loads(done.stdout)
    except json.JSONDecodeError:
        raise ClaudeFailed(
            f"exit {done.returncode}: {(done.stderr or done.stdout)[:300]}"
        ) from None
    if reply.get("is_error") or "structured_output" not in reply:
        raise ClaudeFailed(f"no usable answer: {str(reply.get('result'))[:300]}")
    return reply


def prepare(mode: str, answer: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """The SQL and parameters for an answer, or a SemanticError for the governed path."""
    if mode == "governed":
        compiled = compile_query(Query.from_dict(answer.get("query") or {}))
        return compiled.sql, compiled.params
    return (answer.get("sql") or "").strip().rstrip(";"), None


def ask(question: Question, mode: str, dsn: str, claude: str) -> dict[str, Any]:
    """Ask one question, check and run the answer, and return the record to save."""
    role = PERSONAS[question.persona]
    system = system_prompt(mode, question.persona, dsn)
    schema = governed_schema() if mode == "governed" else baseline_schema()
    attempts: list[dict[str, Any]] = []
    note = ""
    started = time.monotonic()
    with psycopg.connect(dsn, autocommit=True) as owner, connect(dsn, role) as conn:
        catalog = Catalog(owner)
        for _ in range(2):
            prompt = f"Question: {question.question}"
            if note:
                prompt += f"\n\nYour previous answer could not be used: {note}\nAnswer again."
            reply = call(claude, system, prompt, schema)
            answer = reply["structured_output"]
            attempt: dict[str, Any] = {
                "answer": answer,
                "usage": reply.get("usage", {}),
                "estimated_api_cost_usd": reply.get("total_cost_usd"),
            }
            attempts.append(attempt)
            if answer["action"] != "answer":
                break
            try:
                sql, params = prepare(mode, answer)
            except (SemanticError, TypeError, ValueError) as e:
                note = f"the definitions cannot express it: {e}"
                attempt["refused_by"] = {"compiler": str(e)}
                continue
            verdict = check(sql, conn, role, catalog, params)
            attempt["sql"], attempt["params"] = sql, {k: str(v) for k, v in (params or {}).items()}
            attempt["cost"] = verdict.cost
            if not verdict.ok:
                note = "; ".join(p.message for p in verdict.problems)
                attempt["refused_by"] = {"checks": [p.__dict__ for p in verdict.problems]}
                continue
            try:
                result = run(sql, conn, params)
            except psycopg.Error as e:
                note = f"the database returned an error: {e.diag.message_primary or e}"
                attempt["refused_by"] = {"database": note}
                continue
            attempt["result"] = {
                "columns": result.columns,
                "rows": [[normalise(v) for v in r] for r in result.rows],
                "truncated": result.truncated,
            }
            break
    final = attempts[-1]
    outcome = final["answer"]["action"]
    if outcome == "answer" and "result" not in final:
        outcome = "failed"  # still refused by the compiler, the checks or the database
    return {
        "question": question.id,
        "mode": mode,
        "persona": question.persona,
        "model": MODEL,
        "effort": EFFORT,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "system_prompt_sha256": hashlib.sha256(system.encode()).hexdigest(),
        "outcome": outcome,
        "attempts": attempts,
        "duration_s": round(time.monotonic() - started, 1),
    }


def path_for(mode: str, qid: str) -> Path:
    return RECORDED / mode / f"{qid}.json"


def save(record: dict[str, Any]) -> Path:
    path = path_for(record["mode"], record["question"])
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, indent=1, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path
