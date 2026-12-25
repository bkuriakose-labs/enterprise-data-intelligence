"""Turn a semantic query into SQL, using only the definitions in semantic/model.yml.

A semantic query names metrics, dimensions, an optional time range and grain, filters on
dimensions, an order and a limit. The compiler writes the SQL itself, so every answer uses the
agreed definitions; filter values and dates are passed as parameters, never pasted into the SQL.
All metrics in one query must belong to the same fact table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import yaml

MODEL = Path(__file__).with_name("model.yml")
GRAINS = ("day", "week", "month", "quarter", "year")
OPERATORS = ("=", "!=", ">", ">=", "<", "<=", "in", "not in")
MAX_LIMIT = 1000
_REF = re.compile(r"\b([a-z_]+)\.[a-z_]+\b")


class SemanticError(ValueError):
    """The query asks for something the definitions do not provide."""


@dataclass(frozen=True)
class Fact:
    name: str
    table: str
    alias: str
    time: str
    joins: dict[str, dict[str, str]]
    dimensions: dict[str, dict[str, str]]
    metrics: dict[str, dict[str, str]]
    description: str = ""
    time_meaning: str = ""


@dataclass(frozen=True)
class Model:
    facts: dict[str, Fact]
    not_available: dict[str, str]

    def fact_of(self, metric: str) -> Fact:
        for fact in self.facts.values():
            if metric in fact.metrics:
                return fact
        if metric in self.not_available:
            raise SemanticError(f"not in the data: {self.not_available[metric]}")
        raise SemanticError(f"unknown metric {metric!r}")


@cache
def load(path: Path = MODEL) -> Model:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    facts = {
        name: Fact(
            name=name,
            table=f["table"],
            alias=f.get("alias", name),
            time=f["time"],
            joins=f.get("joins", {}),
            dimensions=f.get("dimensions", {}),
            metrics=f["metrics"],
            description=f.get("description", ""),
            time_meaning=f.get("time_meaning", ""),
        )
        for name, f in raw["facts"].items()
    }
    return Model(facts, raw.get("not_available", {}))


@dataclass
class Query:
    metrics: list[str]
    dimensions: list[str] = field(default_factory=list)
    grain: str | None = None
    start: date | None = None  # inclusive
    end: date | None = None  # exclusive
    filters: list[dict[str, Any]] = field(default_factory=list)
    order_by: list[dict[str, Any]] = field(default_factory=list)
    limit: int = 100

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Query:
        unknown = set(d) - set(cls.__dataclass_fields__)
        if unknown:
            raise SemanticError(f"unknown query fields: {sorted(unknown)}")
        d = dict(d)
        for key in ("start", "end"):
            if isinstance(d.get(key), str):
                d[key] = date.fromisoformat(d[key])
        return cls(**d)


@dataclass(frozen=True)
class Compiled:
    sql: str
    params: dict[str, Any]
    fact: str
    columns: list[str]


def compile_query(query: Query, model: Model | None = None) -> Compiled:
    model = model or load()
    if not query.metrics:
        raise SemanticError("a query needs at least one metric")
    facts = {model.fact_of(m).name for m in query.metrics}
    if len(facts) > 1:
        raise SemanticError(f"metrics come from different tables ({', '.join(sorted(facts))})")
    fact = model.facts[facts.pop()]

    if query.grain is not None and query.grain not in GRAINS:
        raise SemanticError(f"grain must be one of {', '.join(GRAINS)}")
    if type(query.limit) is not int or not 1 <= query.limit <= MAX_LIMIT:
        raise SemanticError(f"limit must be between 1 and {MAX_LIMIT}")
    if query.start and query.end and query.start >= query.end:
        raise SemanticError("start must come before end")

    def dimension(name: str) -> str:
        if name not in fact.dimensions:
            raise SemanticError(f"{name!r} is not a dimension of {fact.name}")
        return fact.dimensions[name]["expr"]

    select, group, columns, params = [], [], [], {}
    if query.grain:
        select.append(f"date_trunc('{query.grain}', {fact.time})::date as {query.grain}")
        group.append(str(len(select)))
        columns.append(query.grain)
    for name in query.dimensions:
        select.append(f"{dimension(name)} as {name}")
        group.append(str(len(select)))
        columns.append(name)
    for name in query.metrics:
        m = fact.metrics[name]
        expr = m["expr"]
        if m.get("filter"):
            # Put the metric's own filter inside each aggregate, so metrics with different
            # filters can share one query.
            expr = re.sub(
                r"\b(count|sum|avg|min|max)\(([^()]*(?:\([^()]*\)[^()]*)*)\)",
                lambda g, f=m["filter"]: f"{g.group(1)}({g.group(2)}) filter (where {f})",
                expr,
            )
        select.append(f"{expr} as {name}")
        columns.append(name)

    where = []
    if query.start:
        where.append(f"{fact.time} >= %(start)s")
        params["start"] = query.start
    if query.end:
        where.append(f"{fact.time} < %(end)s")
        params["end"] = query.end
    for i, f in enumerate(query.filters):
        op = str(f.get("op", "=")).lower()
        if op not in OPERATORS:
            raise SemanticError(f"filter operator must be one of {', '.join(OPERATORS)}")
        key = f"f{i}"
        if op in ("in", "not in"):
            values = f.get("value")
            if not isinstance(values, list) or not values:
                raise SemanticError(f"{op!r} needs a non-empty list of values")
            where.append(
                f"{'not ' if op == 'not in' else ''}{dimension(f['dimension'])} = any(%({key})s)"
            )
        else:
            where.append(f"{dimension(f['dimension'])} {op} %({key})s")
        params[key] = f.get("value")

    order = []
    for o in query.order_by:
        if o.get("field") not in columns:
            raise SemanticError(f"can only order by a selected field, not {o.get('field')!r}")
        order.append(f"{o['field']} {'desc' if o.get('desc') else 'asc'} nulls last")
    if not order and query.grain:
        order.append(query.grain)
    elif order:
        # Ties in a ranking are broken by the time period and dimensions, so a top-N is the
        # same every time.
        order += columns[: len(columns) - len(query.metrics)]

    used = set(_REF.findall(" ".join(select + where)))
    joins = [
        f"left join {j['table']} as {name} on {j['condition']}"
        for name, j in fact.joins.items()
        if name in used
    ]
    sql = "\n".join(
        [f"select {', '.join(select)}", f"from {fact.table} as {fact.alias}", *joins]
        + ([f"where {' and '.join(where)}"] if where else [])
        + ([f"group by {', '.join(group)}"] if group else [])
        + ([f"order by {', '.join(order)}"] if order else [])
        + [f"limit {query.limit}"]
    )
    return Compiled(sql, params, fact.name, columns)
