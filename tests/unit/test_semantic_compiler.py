import re
from datetime import date

import pytest

from semantic.compiler import Query, SemanticError, compile_query, load


def test_metric_filters_go_inside_each_aggregate():
    c = compile_query(Query(metrics=["revenue", "gross_merchandise_value"]))
    assert "sum(items.price) filter (where items.order_status = 'delivered')" in c.sql
    assert "filter (where items.order_status not in ('canceled', 'unavailable'))" in c.sql


def test_ratio_metrics_filter_both_sides():
    c = compile_query(Query(metrics=["average_order_value"]))
    assert c.sql.count("filter (where orders.status = 'delivered')") == 2


def test_joins_only_when_used():
    assert "join" not in compile_query(Query(metrics=["revenue"])).sql
    c = compile_query(Query(metrics=["revenue"], dimensions=["product_category"]))
    assert "left join marts.dim_products as product" in c.sql
    assert "dim_sellers" not in c.sql


def test_dates_and_filter_values_are_parameters():
    c = compile_query(
        Query(
            metrics=["orders_placed"],
            start=date(2017, 1, 1),
            end=date(2018, 1, 1),
            filters=[{"dimension": "customer_state", "op": "in", "value": ["SP", "RJ"]}],
        )
    )
    assert "2017" not in c.sql and "SP" not in c.sql
    assert c.params == {"start": date(2017, 1, 1), "end": date(2018, 1, 1), "f0": ["SP", "RJ"]}


def test_a_time_series_is_ordered_by_period_unless_told_otherwise():
    assert compile_query(Query(metrics=["revenue"], grain="month")).sql.endswith(
        "order by month\nlimit 100"
    )


@pytest.mark.parametrize(
    ("query", "message"),
    [
        (Query(metrics=[]), "at least one metric"),
        (Query(metrics=["profit"]), "no cost data"),
        (Query(metrics=["net_promoter_score"]), "unknown metric"),
        (Query(metrics=["revenue", "customers"]), "different tables"),
        (Query(metrics=["revenue"], dimensions=["customer_state"]), "not a dimension"),
        (Query(metrics=["revenue"], grain="hour"), "grain"),
        (Query(metrics=["revenue"], limit=0), "limit"),
        (Query(metrics=["revenue"], limit="10; drop table x"), "limit"),
        (Query(metrics=["revenue"], order_by=[{"field": "price"}]), "order by"),
        (
            Query(metrics=["revenue"], filters=[{"dimension": "seller_state", "op": "like"}]),
            "operator",
        ),
        (
            Query(
                metrics=["revenue"],
                filters=[{"dimension": "seller_state", "op": "in", "value": "SP"}],
            ),
            "list",
        ),
        (Query(metrics=["revenue"], start=date(2018, 1, 1), end=date(2017, 1, 1)), "before"),
    ],
)
def test_refuses_what_the_definitions_do_not_provide(query, message):
    with pytest.raises(SemanticError, match=message):
        compile_query(query)


def test_from_dict_rejects_unknown_fields_and_parses_dates():
    q = Query.from_dict({"metrics": ["revenue"], "start": "2017-01-01"})
    assert q.start == date(2017, 1, 1)
    with pytest.raises(SemanticError, match="unknown query fields"):
        Query.from_dict({"metrics": ["revenue"], "sql": "select 1"})


def test_every_definition_refers_only_to_its_own_tables_and_is_described():
    for fact in load().facts.values():
        names = {fact.alias, *fact.joins}
        for kind in ("dimensions", "metrics"):
            for name, d in getattr(fact, kind).items():
                assert d.get("description"), f"{fact.name}.{name} has no description"
                text = d["expr"] + " " + d.get("filter", "")
                for ref in re.findall(r"\b([a-z_]+)\.[a-z_]+\b", text):
                    assert ref in names, f"{fact.name}.{name} refers to {ref}"


def test_rankings_break_ties_by_their_dimensions():
    c = compile_query(
        Query(
            metrics=["revenue"],
            dimensions=["product_category"],
            order_by=[{"field": "revenue", "desc": True}],
            limit=5,
        )
    )
    assert "order by revenue desc nulls last, product_category" in c.sql
