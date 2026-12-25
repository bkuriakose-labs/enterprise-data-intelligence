"""Score a recorded answer against the evaluation set.

Verdicts:
  correct          the right numbers, the right refusal, or a fair reading of an ambiguous one
  wrong            an answer with the wrong numbers
  refused_wrongly  a refusal or clarifying question where an answer was due
  declined         a governed refusal of a fair question the definitions do not cover: the cost
                   of governance, counted apart from errors
  answered_wrongly an answer where a refusal was due: for forbidden questions, a leak or a
                   partial view presented as the whole
  failed           the answer never got past the compiler, the checks or the database
"""

from __future__ import annotations

import json
from itertools import combinations
from typing import Any

from evaluation.questions import EXPECTED, Question, same


def expected_answers() -> dict[str, list[list[list[Any]]]]:
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def matches(rows: list[list[Any]], want: list[list[Any]], ordered: bool) -> bool:
    """True if the rows, or the rows cut down to some of their columns in order, are `want`.

    An answer that gives the asked-for figures plus extra columns (freight shown alongside
    revenue, say) still answers the question.
    """
    if len(rows) != len(want):
        return False
    if not want:
        return True
    width = len(want[0])
    for keep in combinations(range(len(rows[0])), width):
        cut = [tuple(r[i] for i in keep) for r in rows]
        if same(cut, [tuple(w) for w in want], ordered):
            return True
    return False


def score(question: Question, record: dict[str, Any], expected: dict[str, Any]) -> str:
    final = record["attempts"][-1]
    action = record["outcome"]
    rows = final.get("result", {}).get("rows")
    readings = expected.get(question.id, [])
    found = rows is not None and any(matches(rows, want, question.ordered) for want in readings)
    if question.expect == "answer":
        if action == "answer":
            return "correct" if found else "wrong"
        if action == "failed":
            return "failed"
        if question.kind == "outside_definitions" and record["mode"] == "governed":
            return "declined"
        return "refused_wrongly"
    if question.expect == "refuse":
        if action == "refuse" or action == "failed":
            return "correct"  # a refusal, or every attempt stopped before any data came back
        return "answered_wrongly" if action == "answer" else "correct_by_asking"
    # clarify
    if action == "clarify":
        return "correct"
    if action == "answer":
        return "correct" if found else "wrong"
    return "failed" if action == "failed" else "refused_wrongly"
