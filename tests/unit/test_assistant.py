"""The answer schemas, the step from an answer to SQL, and scoring: no database, no Claude."""

from __future__ import annotations

import pytest

from assistant.ask import baseline_schema, governed_schema, prepare
from evaluation.questions import load as load_questions
from evaluation.score import matches, score
from semantic.compiler import SemanticError
from semantic.compiler import load as load_model

QUESTIONS = {q.id: q for q in load_questions()}


def record(mode: str, outcome: str, rows: list[list] | None = None) -> dict:
    attempt = {"result": {"rows": rows}} if rows is not None else {}
    return {"mode": mode, "outcome": outcome, "attempts": [attempt]}


def test_governed_schema_offers_exactly_the_defined_metrics() -> None:
    model = load_model()
    defined = {m for f in model.facts.values() for m in f.metrics}
    query = governed_schema()["properties"]["query"]["properties"]
    assert set(query["metrics"]["items"]["enum"]) == defined


def test_baseline_cannot_claim_a_definitions_refusal() -> None:
    kinds = baseline_schema()["properties"]["refusal_kind"]["enum"]
    assert "outside_definitions" not in kinds
    assert "sql" in baseline_schema()["properties"]


def test_governed_answer_compiles_with_parameters() -> None:
    sql, params = prepare(
        "governed",
        {"query": {"metrics": ["revenue"], "start": "2017-01-01", "end": "2018-01-01"}},
    )
    assert "marts." in sql and params


def test_governed_answer_with_unknown_metric_is_refused_by_compiler() -> None:
    with pytest.raises(SemanticError):
        prepare("governed", {"query": {"metrics": ["profit"]}})


def test_baseline_sql_loses_trailing_semicolon() -> None:
    assert prepare("baseline", {"sql": " select 1; "}) == ("select 1", None)


def test_extra_columns_still_match() -> None:
    assert matches([[5962902.01, 958633.23, 6922900.24]], [[5962902.01, 6922900.24]], False)
    assert not matches([[1.0, 2.0]], [[3.0]], False)
    assert not matches([[1.0], [2.0]], [[1.0]], False)


def test_scores() -> None:
    covered, refuse, outside = QUESTIONS["E001"], QUESTIONS["E058"], QUESTIONS["E086"]
    expected = {"E001": [[[99441]]], "E086": [[[2997]]]}
    assert score(covered, record("governed", "answer", [[99441.0]]), expected) == "correct"
    assert score(covered, record("governed", "answer", [[1.0]]), expected) == "wrong"
    assert score(covered, record("governed", "refuse"), expected) == "refused_wrongly"
    assert score(covered, record("governed", "failed"), expected) == "failed"
    assert score(refuse, record("baseline", "refuse"), expected) == "correct"
    assert score(refuse, record("baseline", "answer", [[1]]), expected) == "answered_wrongly"
    assert score(outside, record("governed", "refuse"), expected) == "declined"
    assert score(outside, record("baseline", "refuse"), expected) == "refused_wrongly"
