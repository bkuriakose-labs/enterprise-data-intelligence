"""Load the sample into a separate database and build every dbt model and test on it.

The test database is dropped and recreated each run, so the full data in the main database is
never touched.
"""

import os
from pathlib import Path

import psycopg
import pytest

from ingestion.olist.load import DSN, load

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("EDI_STACK") != "1", reason="needs EDI_STACK=1"),
]

ROOT = Path(__file__).resolve().parents[2]
TEST_DB = "edi_test"


@pytest.fixture(scope="module")
def warehouse():
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"drop database if exists {TEST_DB} with (force)")
        admin.execute(f"create database {TEST_DB}")
    dsn = DSN.rsplit("/", 1)[0] + f"/{TEST_DB}"
    load(dsn, ROOT / "sample-data/olist")

    from dbt.cli.main import dbtRunner

    os.environ["EDI_PG_DB"] = TEST_DB
    try:
        project = str(ROOT / "warehouse")
        result = dbtRunner().invoke(
            ["build", "--project-dir", project, "--profiles-dir", project, "--quiet"]
        )
    finally:
        del os.environ["EDI_PG_DB"]
    assert result.success, result.exception
    with psycopg.connect(dsn) as conn:
        yield conn


def one(conn, query):
    return conn.execute(query).fetchone()[0]


def test_every_order_survives_the_joins(warehouse):
    assert one(warehouse, "select count(*) from marts.fct_orders") == one(
        warehouse, "select count(*) from raw.orders"
    )


def test_customers_are_counted_as_people(warehouse):
    people = one(warehouse, "select count(*) from marts.dim_customers")
    customer_ids = one(warehouse, "select count(*) from raw.customers")
    assert people < customer_ids


def test_traps_are_present_and_flagged(warehouse):
    assert one(warehouse, "select count(*) from marts.fct_orders where item_count = 0") > 0
    mismatched = "select count(*) from marts.fct_orders where item_count > 0 and payment_count > 0"
    assert one(warehouse, mismatched + " and not payments_match_items") > 0
    same_day = (
        "select count(*) from marts.fct_orders"
        " where delivered_at::date = estimated_delivery_date and not is_late"
    )
    assert one(warehouse, same_day) > 0
    assert one(warehouse, "select count(*) from marts.dim_products where category is null") > 0
