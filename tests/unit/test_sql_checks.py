import pytest

from checks.sql import inspect


class FakeCatalog:
    """marts.orders with a hidden column, marts.secret with nothing readable."""

    tables = {
        "marts.orders": {"order_id": True, "state": True, "paid": False},
        "marts.products": {"product_id": True, "city": True},
        "marts.secret": {"x": False},
    }

    def columns(self, role, table):
        return self.tables.get(table)


def verdict(sql):
    return inspect(sql, "role", FakeCatalog())


@pytest.mark.parametrize(
    "sql",
    [
        "select state, count(*) from marts.orders group by 1",
        "with x as (select order_id from marts.orders) select count(*) from x",
        "select o.state from marts.orders o join marts.products p on p.product_id = o.order_id",
        "select p.* from marts.products p",
        "select state from marts.orders union all select city from marts.products",
    ],
)
def test_ordinary_reads_pass(sql):
    v = verdict(sql)
    assert v.ok, v.problems


@pytest.mark.parametrize(
    ("sql", "code"),
    [
        ("selec count(* from", "parse_error"),
        ("select 1; select 2", "one_statement"),
        ("delete from marts.orders", "read_only"),
        ("with x as (delete from marts.orders returning *) select * from x", "read_only"),
        ("select order_id into marts.copy from marts.orders", "read_only"),
        ("select order_id from marts.orders for update", "read_only"),
        ("set role admin", "read_only"),
        ("copy marts.orders to '/tmp/out'", "read_only"),
        ("select pg_sleep(30)", "function"),
        ("select set_config('role', 'admin', false)", "function"),
        ("select count(*) from orders", "schema"),
        ("select count(*) from raw.orders", "table"),
        ("select count(*) from marts.missing", "table"),
        ("select count(*) from marts.secret", "table"),
        ("select paid from marts.orders", "column"),
        ("select o.paid from marts.orders o", "column"),
        ("select * from marts.orders", "column"),
        ("select o.* from marts.orders o", "column"),
        ("select o.revenue from marts.orders o", "column"),
    ],
)
def test_unsafe_or_unavailable_queries_are_refused_with_a_reason(sql, code):
    v = verdict(sql)
    assert not v.ok
    assert code in {p.code for p in v.problems}, v.problems


def test_count_star_is_not_select_star():
    assert verdict("select count(*) from marts.orders").ok
