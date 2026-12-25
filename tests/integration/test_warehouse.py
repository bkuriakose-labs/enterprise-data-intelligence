"""The dbt models on the sample: nothing lost, people counted as people, traps flagged."""

import pytest

pytestmark = pytest.mark.integration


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
