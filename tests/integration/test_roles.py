"""Each persona sees exactly what docs/architecture-decisions/0003 says, enforced by PostgreSQL."""

import psycopg
import pytest

from security.apply import persona_dsn
from tests.integration.conftest import TEST_DSN

pytestmark = pytest.mark.integration

ALLOWED, DENIED = "allowed", "denied"
CASES = {
    "select count(*) from marts.fct_orders": (ALLOWED, ALLOWED, DENIED),
    "select sum(payments_value) from marts.fct_orders": (DENIED, ALLOWED, DENIED),
    "select count(*) from marts.fct_payments": (DENIED, ALLOWED, DENIED),
    "select count(*) from marts.fct_order_items": (ALLOWED, ALLOWED, ALLOWED),
    "select count(*) from marts.fct_reviews": (ALLOWED, ALLOWED, DENIED),
    "select count(state) from marts.dim_customers": (ALLOWED, ALLOWED, DENIED),
    "select count(city) from marts.dim_customers": (DENIED, DENIED, DENIED),
    "select count(zip_prefix) from marts.dim_customers": (DENIED, DENIED, DENIED),
    "select count(*) from marts.dim_products": (ALLOWED, ALLOWED, ALLOWED),
    "select count(*) from raw.orders": (DENIED, DENIED, DENIED),
    "select count(*) from staging.stg_orders": (DENIED, DENIED, DENIED),
}
PERSONAS = ("edi_analyst", "edi_finance", "edi_regional_sp")


@pytest.mark.parametrize("query", CASES)
@pytest.mark.parametrize("persona", PERSONAS)
def test_access(warehouse, persona, query):
    expected = CASES[query][PERSONAS.index(persona)]
    with psycopg.connect(persona_dsn(TEST_DSN, persona)) as conn:
        try:
            conn.execute(query).fetchone()
            got = ALLOWED
        except psycopg.errors.InsufficientPrivilege:
            got = DENIED
    assert got == expected


def test_regional_manager_sees_only_their_region(warehouse):
    owner = warehouse.execute(
        "select count(*) from marts.fct_order_items where seller_state = 'SP'"
    ).fetchone()[0]
    with psycopg.connect(persona_dsn(TEST_DSN, "edi_regional_sp")) as conn:
        seen, states = conn.execute(
            "select count(*), array_agg(distinct seller_state) from marts.fct_order_items"
        ).fetchone()
        sellers = conn.execute("select array_agg(distinct state) from marts.dim_sellers").fetchone()
    assert seen == owner > 0
    assert states == ["SP"] and sellers[0] == ["SP"]


def test_analyst_and_finance_see_every_row_despite_row_security(warehouse):
    total = warehouse.execute("select count(*) from marts.fct_order_items").fetchone()[0]
    for persona in ("edi_analyst", "edi_finance"):
        with psycopg.connect(persona_dsn(TEST_DSN, persona)) as conn:
            assert conn.execute("select count(*) from marts.fct_order_items").fetchone()[0] == total


@pytest.mark.parametrize("persona", PERSONAS)
def test_personas_cannot_write_or_switch_role(warehouse, persona):
    with psycopg.connect(persona_dsn(TEST_DSN, persona), autocommit=True) as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("delete from marts.dim_products")
        conn.execute("set default_transaction_read_only = off")  # a user may turn this off
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("delete from marts.dim_products")  # but has no right to write
        other = next(p for p in PERSONAS if p != persona)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"set role {other}")
