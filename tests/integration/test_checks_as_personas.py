"""The checks as each persona on the test database, and safe execution."""

import psycopg
import pytest

from checks.sql import MAX_ROWS, Catalog, check, connect, run
from evaluation.questions import PERSONAS, load
from semantic.compiler import Query, compile_query
from tests.integration.conftest import TEST_DSN

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def catalog(warehouse):
    return Catalog(warehouse)


def gold_queries():
    for q in load():
        for reading in q.readings:
            if reading.semantic:
                yield q.id, PERSONAS[q.persona], reading.semantic


@pytest.mark.parametrize(("qid", "role", "semantic"), list(gold_queries()), ids=lambda x: str(x))
def test_every_gold_semantic_query_passes_the_checks_as_its_persona(catalog, qid, role, semantic):
    compiled = compile_query(Query.from_dict(semantic))
    with connect(TEST_DSN, role) as conn:
        verdict = check(compiled.sql, conn, role, catalog, compiled.params)
    assert verdict.ok, (qid, verdict.problems)


@pytest.mark.parametrize(
    ("role", "sql", "code"),
    [
        ("edi_analyst", "select sum(payments_value) from marts.fct_orders", "column"),
        ("edi_analyst", "select count(*) from marts.fct_payments", "table"),
        ("edi_finance", "select city from marts.dim_customers", "column"),
        ("edi_regional_sp", "select count(*) from marts.fct_orders", "table"),
        (
            "edi_analyst",
            # a cross join far too big even on the sample (the full data refuses two copies)
            "select count(*) from marts.fct_order_items a, marts.fct_order_items b,"
            " marts.fct_order_items c, marts.fct_order_items d",
            "cost",
        ),
    ],
)
def test_refusals_as_personas(catalog, role, sql, code):
    with connect(TEST_DSN, role) as conn:
        verdict = check(sql, conn, role, catalog)
    assert not verdict.ok and verdict.problems[0].code == code, verdict.problems


def test_run_caps_rows_and_says_so(warehouse):
    with connect(TEST_DSN, "edi_analyst") as conn:
        result = run(
            "select a.order_id from marts.fct_orders a cross join marts.fct_orders b", conn
        )
    assert len(result.rows) == MAX_ROWS and result.truncated


def test_run_is_read_only_even_if_a_check_were_missed(warehouse):
    with connect(TEST_DSN, "edi_analyst") as conn:
        conn.execute("set default_transaction_read_only = off")
        with pytest.raises(
            (psycopg.errors.ReadOnlySqlTransaction, psycopg.errors.InsufficientPrivilege)
        ):
            run("delete from marts.dim_products", conn)
