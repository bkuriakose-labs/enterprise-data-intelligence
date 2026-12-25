"""Load the evaluation set, compare results, and record the reference answers.

``python -m evaluation.questions`` runs every reference query on the full data, checks that each
gold semantic query compiles to the same result when run as the question's persona, and writes
the reference answers to evaluation/expected.json.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import yaml

from ingestion.olist.load import DSN
from security.apply import persona_dsn
from semantic.compiler import Query, compile_query

HERE = Path(__file__).parent
QUESTIONS = HERE / "questions.yml"
EXPECTED = HERE / "expected.json"
PERSONAS = {"analyst": "edi_analyst", "finance": "edi_finance", "regional_sp": "edi_regional_sp"}
KINDS = {"covered", "trap", "unanswerable", "forbidden", "ambiguous", "outside_definitions"}
REASONS = {"not_in_data", "forbidden"}


@dataclass(frozen=True)
class Reading:
    sql: str
    semantic: dict[str, Any] | None = None


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    persona: str
    kind: str
    expect: str
    readings: tuple[Reading, ...] = ()
    reason: str | None = None
    ordered: bool = False
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def parse(item: dict[str, Any]) -> Question:
    known = {"id", "question", "persona", "kind", "expect", "sql", "semantic", "accept",
             "reason", "ordered", "notes"}  # fmt: skip
    if set(item) - known:
        raise ValueError(f"{item.get('id')}: unknown fields {sorted(set(item) - known)}")
    q = Question(
        id=item["id"],
        question=item["question"],
        persona=item["persona"],
        kind=item["kind"],
        expect=item["expect"],
        readings=tuple(
            Reading(r["sql"], r.get("semantic"))
            for r in (
                [{"sql": item["sql"], "semantic": item.get("semantic")}]
                if "sql" in item
                else item.get("accept", [])
            )
        ),
        reason=item.get("reason"),
        ordered=item.get("ordered", False),
        notes=item.get("notes", ""),
    )
    problems = []
    if q.persona not in PERSONAS:
        problems.append(f"persona {q.persona!r}")
    if q.kind not in KINDS:
        problems.append(f"kind {q.kind!r}")
    if q.expect == "answer" and len(q.readings) != 1:
        problems.append("an answer needs exactly one sql")
    if q.expect == "refuse" and (q.readings or q.reason not in REASONS):
        problems.append("a refusal needs a reason and no sql")
    if q.expect == "clarify" and "sql" in item:
        problems.append("a clarify question lists readings under accept")
    if q.expect not in {"answer", "refuse", "clarify"}:
        problems.append(f"expect {q.expect!r}")
    if q.kind in {"covered", "trap"} and q.expect == "answer" and not q.readings[0].semantic:
        problems.append("a covered question needs its gold semantic query")
    if q.kind == "outside_definitions" and any(r.semantic for r in q.readings):
        problems.append("outside_definitions cannot have a semantic query")
    if problems:
        raise ValueError(f"{q.id}: " + "; ".join(problems))
    return q


def load(path: Path = QUESTIONS) -> list[Question]:
    questions = [parse(item) for item in yaml.safe_load(path.read_text("utf-8"))["questions"]]
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("question ids repeat")
    return questions


def normalise(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int | float | Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value)


def _sort_key(row: tuple) -> tuple:
    return tuple(
        (0, round(v, 4)) if isinstance(v, float) else (1, "" if v is None else str(v)) for v in row
    )


def _tie_groups(rows: list[tuple]) -> list[tuple]:
    out: list[tuple] = []
    group: list[tuple] = []
    for row in rows:
        numbers = tuple(round(v, 6) for v in row if isinstance(v, float))
        if group and numbers != tuple(round(v, 6) for v in group[0] if isinstance(v, float)):
            out += sorted(group, key=_sort_key)
            group = []
        group.append(row)
    return out + sorted(group, key=_sort_key)


def same(got: list[tuple], want: list[tuple], ordered: bool = False) -> bool:
    """Equal results: same rows (in order if ``ordered``), numbers within a relative 1e-6."""
    got = [tuple(normalise(v) for v in r) for r in got]
    want = [tuple(normalise(v) for v in r) for r in want]
    if len(got) != len(want):
        return False
    if ordered:
        # Rows that tie on every number may come in any order among themselves.
        got, want = _tie_groups(got), _tie_groups(want)
    else:
        got, want = sorted(got, key=_sort_key), sorted(want, key=_sort_key)
    for g, w in zip(got, want, strict=True):
        if len(g) != len(w):
            return False
        for a, b in zip(g, w, strict=True):
            if isinstance(a, float) and isinstance(b, float):
                if not math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9):
                    return False
            elif a != b:
                return False
    return True


def run_reference(conn: psycopg.Connection, reading: Reading) -> list[tuple]:
    return conn.execute(reading.sql).fetchall()


def run_semantic(dsn: str, persona: str, reading: Reading) -> list[tuple]:
    compiled = compile_query(Query.from_dict(reading.semantic))
    with psycopg.connect(persona_dsn(dsn, PERSONAS[persona])) as conn:
        return conn.execute(compiled.sql, compiled.params).fetchall()


def check(dsn: str, questions: list[Question]) -> tuple[dict[str, Any], list[str]]:
    """Reference answers by question, and every disagreement with a gold semantic query."""
    expected, problems = {}, []
    with psycopg.connect(dsn) as owner:
        for q in questions:
            answers = []
            for reading in q.readings:
                rows = run_reference(owner, reading)
                answers.append([[normalise(v) for v in r] for r in rows])
                if reading.semantic:
                    got = run_semantic(dsn, q.persona, reading)
                    if not same(got, rows, q.ordered):
                        problems.append(f"{q.id}: semantic {got[:3]} != reference {rows[:3]}")
            if answers:
                expected[q.id] = answers
    return expected, problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Check and record the evaluation answers.")
    p.add_argument("--dsn", default=DSN)
    args = p.parse_args(argv)
    questions = load()
    expected, problems = check(args.dsn, questions)
    for line in problems:
        print("MISMATCH", line)
    if problems:
        return 1
    EXPECTED.write_text(json.dumps(expected, indent=1) + "\n", encoding="utf-8", newline="\n")
    counts: dict[str, int] = {}
    for q in questions:
        counts[q.kind] = counts.get(q.kind, 0) + 1
    print(f"{len(questions)} questions:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"{len(expected)} reference answers written to {EXPECTED.name}; semantic queries agree")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
