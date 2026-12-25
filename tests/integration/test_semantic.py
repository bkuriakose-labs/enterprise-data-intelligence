"""Every definition compiles and runs, and answers match hand-written SQL on the raw data."""

import pytest

from semantic.compiler import Query, compile_query, load

pytestmark = pytest.mark.integration


def every_query():
    for fact in load().facts.values():
        for metric in fact.metrics:
            yield Query(metrics=[metric], grain="month")
            for dimension in fact.dimensions:
                yield Query(metrics=[metric], dimensions=[dimension])


QUERIES = list(every_query())


@pytest.mark.parametrize("query", QUERIES, ids=lambda q: f"{q.metrics[0]}-{q.dimensions}")
def test_every_metric_runs_with_every_dimension(warehouse, query):
    c = compile_query(query)
    warehouse.execute(c.sql, c.params).fetchall()


REFERENCE = {
    "customers": "select count(distinct customer_unique_id) from raw.customers c"
    " join raw.orders o using (customer_id)",
    "revenue": "select sum(i.price::numeric) from raw.order_items i join raw.orders o"
    " using (order_id) where o.order_status = 'delivered'",
    "delivered_orders": "select count(*) from raw.orders where order_status = 'delivered'",
    "late_delivery_rate": "select avg(case when order_delivered_customer_date::date"
    " > order_estimated_delivery_date::date then 1.0 else 0 end) from raw.orders"
    " where order_status = 'delivered' and order_delivered_customer_date is not null",
}


@pytest.mark.parametrize("metric", REFERENCE)
def test_definitions_match_hand_written_sql(warehouse, metric):
    c = compile_query(Query(metrics=[metric]))
    got = warehouse.execute(c.sql, c.params).fetchone()[0]
    want = warehouse.execute(REFERENCE[metric]).fetchone()[0]
    assert float(got) == pytest.approx(float(want))


def test_filters_are_parameters_not_sql(warehouse):
    c = compile_query(
        Query(
            metrics=["orders_placed"],
            filters=[{"dimension": "customer_state", "value": "SP' or '1'='1"}],
        )
    )
    assert "1'='1" not in c.sql
    assert warehouse.execute(c.sql, c.params).fetchone()[0] == 0
