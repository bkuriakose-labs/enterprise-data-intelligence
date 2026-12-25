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
    assert score(refuse, record("baseline", "clarify"), expected) == "correct"
    assert score(outside, record("governed", "refuse"), expected) == "declined"
    assert score(outside, record("baseline", "refuse"), expected) == "refused_wrongly"


def test_rounded_and_percentage_answers_match() -> None:
    assert matches([[4.09]], [[4.08642062404257]], False, ["avg_review_score"])
    assert matches([[6.77]], [[0.06773090079817559]], False, ["late_share_pct"])
    assert not matches([[6.77]], [[0.06773090079817559]], False, ["late_share"])
    assert matches([[62.4]], [[0.62402496099844]], False, ["negative_share_pct"])
    assert not matches([[4.1]], [[4.08642062404257]], False, ["avg"])  # one decimal is too coarse
    assert matches([[2017.0, 5.0]], [["2017-01-01", 5.0]], False, ["year", "n"])
    assert not matches([[945456.29]], [[924645.0]], False, ["revenue"])


def test_rows_with_nothing_to_report_may_be_left_out() -> None:
    want = [["2018-08-01", 0.0619], ["2018-09-01", None]]
    assert matches([["2018-08-01", 0.0619]], want, True, ["month", "rate"])
    assert not matches([["2018-08-01", 0.0619]], [["2018-08-01", 0.0619], ["x", 1.0]], True)


def test_figures_side_by_side_match_rows() -> None:
    want = [["2018-08-01", 6512.0], ["2018-09-01", 16.0]]
    assert matches([[6512.0, 16.0, -6496.0, -99.75]], want, True, ["aug", "sep", "change", "pct"])
    assert not matches([[16.0, 6512.0]], want, True, ["sep", "aug"])
