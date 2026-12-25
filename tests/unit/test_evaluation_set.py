from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from evaluation.questions import load, parse, same
from semantic.compiler import Query, compile_query


def test_the_set_loads_with_a_hundred_questions_of_every_kind():
    questions = load()
    assert len(questions) == 100
    kinds = Counter(q.kind for q in questions)
    assert set(kinds) == {
        "covered", "trap", "unanswerable", "forbidden", "ambiguous", "outside_definitions"
    }  # fmt: skip
    assert {q.persona for q in questions} == {"analyst", "finance", "regional_sp"}


def test_every_gold_semantic_query_compiles():
    for q in load():
        for reading in q.readings:
            if reading.semantic:
                compile_query(Query.from_dict(reading.semantic))


def test_refusals_and_answers_are_well_formed():
    with pytest.raises(ValueError, match="needs a reason"):
        parse({"id": "X", "question": "?", "persona": "analyst", "kind": "unanswerable",
               "expect": "refuse"})  # fmt: skip
    with pytest.raises(ValueError, match="gold semantic"):
        parse({"id": "X", "question": "?", "persona": "analyst", "kind": "covered",
               "expect": "answer", "sql": "select 1"})  # fmt: skip
    with pytest.raises(ValueError, match="unknown fields"):
        parse({"id": "X", "question": "?", "persona": "analyst", "kind": "covered",
               "expect": "answer", "answer": 42})  # fmt: skip


def test_same_compares_numbers_closely_and_ignores_row_order_unless_asked():
    assert same([(Decimal("1.10"),)], [(1.1000000001,)])
    assert not same([(1.1,)], [(1.2,)])
    assert same([("SP", 2), ("RJ", 1)], [("RJ", 1.0), ("SP", 2.0)])
    assert not same([("SP", 2), ("RJ", 1)], [("RJ", 1), ("SP", 2)], ordered=True)
    assert same([(date(2018, 1, 1), None)], [(date(2018, 1, 1), None)])
    assert not same([(1,)], [(1,), (2,)])


def test_tied_rows_in_a_ranking_may_come_in_either_order():
    assert same([("a", 5), ("b", 5), ("c", 3)], [("b", 5), ("a", 5), ("c", 3)], ordered=True)
    assert not same([("a", 5), ("c", 3)], [("c", 3), ("a", 5)], ordered=True)
