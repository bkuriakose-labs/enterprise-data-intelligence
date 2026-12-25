"""Check a SQL query before it runs, and run it safely as a persona.

These are safety checks, not correctness checks: they decide whether a query may run, not
whether it answers the question. They apply to every query, including the compiler's output.
PostgreSQL's grants and row policies stay the real control (ADR 0003); the checks refuse early
with a reason a person can read, instead of a database error, and stop queries that would be
too expensive to run at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import psycopg
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from security.apply import persona_dsn

MAX_ROWS = 1000
MAX_COST = 5_000_000  # PostgreSQL planner cost units; ordinary questions plan at 10^3 to 10^5
ALLOWED_SCHEMAS = {"marts"}
# Functions with side effects or access outside the query's data. Grants also stop most of
# these; the list makes the refusal explicit.
FORBIDDEN_FUNCTIONS = {
    "pg_sleep", "pg_sleep_for", "pg_sleep_until", "pg_read_file", "pg_read_binary_file",
    "pg_ls_dir", "pg_stat_file", "pg_terminate_backend", "pg_cancel_backend", "pg_reload_conf",
    "set_config", "lo_import", "lo_export", "dblink", "dblink_exec", "query_to_xml",
    "pg_advisory_lock", "pg_notify", "txid_current", "nextval", "setval",
}  # fmt: skip
WRITES = tuple(
    getattr(exp, name)
    for name in ("Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "Command",
                 "Copy", "Into", "Lock", "Set", "Grant", "TruncateTable", "Transaction")
    if hasattr(exp, name)
)  # fmt: skip


@dataclass(frozen=True)
class Problem:
    code: str
    message: str


@dataclass
class Verdict:
    ok: bool
    problems: list[Problem] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    cost: float | None = None


@dataclass
class Result:
    columns: list[str]
    rows: list[tuple]
    truncated: bool


class Catalog:
    """What a persona may read, asked of PostgreSQL itself so there is one source of truth."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn
        self._columns: dict[tuple[str, str], dict[str, bool]] = {}

    def columns(self, role: str, table: str) -> dict[str, bool] | None:
        """Column name -> readable by ``role``; None if the table does not exist."""
        key = (role, table)
        if key not in self._columns:
            schema, name = table.split(".", 1)
            rows = self.conn.execute(
                "select column_name, has_column_privilege(%s, format('%%I.%%I', table_schema,"
                " table_name), column_name, 'SELECT') from information_schema.columns"
                " where table_schema = %s and table_name = %s order by ordinal_position",
                (role, schema, name),
            ).fetchall()
            self._columns[key] = dict(rows) if rows else None
        return self._columns[key]


def _function_name(node: exp.Func) -> str:
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def inspect(sql: str, role: str, catalog: Catalog) -> Verdict:
    """Everything that can be decided from the query text and the catalog, without running it."""
    problems: list[Problem] = []

    def refuse(code: str, message: str) -> Verdict:
        problems.append(Problem(code, message))
        return Verdict(False, problems)

    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except ParseError as e:
        return refuse("parse_error", f"the query could not be read: {str(e).splitlines()[0]}")
    if len(statements) != 1:
        return refuse("one_statement", "send exactly one statement")
    tree = statements[0]
    if not isinstance(tree, exp.Select | exp.SetOperation):
        return refuse("read_only", "only SELECT queries may run")
    for node in tree.walk():
        if isinstance(node, WRITES):
            return refuse("read_only", f"only reading is allowed, found {type(node).__name__}")
        if isinstance(node, exp.Func) and _function_name(node) in FORBIDDEN_FUNCTIONS:
            return refuse("function", f"the function {_function_name(node)} is not allowed")

    ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    aliases: dict[str, str] = {}
    tables: list[str] = []
    for t in tree.find_all(exp.Table):
        if not t.db and t.name.lower() in ctes:
            continue
        if not t.db:
            problems.append(Problem("schema", f"name the schema of {t.name}, e.g. marts.{t.name}"))
            continue
        full = f"{t.db}.{t.name}".lower()
        if t.db.lower() not in ALLOWED_SCHEMAS:
            problems.append(Problem("table", f"{full} is not available; use the marts schema"))
            continue
        columns = catalog.columns(role, full)
        if columns is None:
            problems.append(Problem("table", f"there is no table {full}"))
            continue
        if not any(columns.values()):
            problems.append(Problem("table", f"{full} is not available to this user"))
            continue
        tables.append(full)
        aliases[t.alias_or_name.lower()] = full

    hidden = {
        table: {c for c, ok in catalog.columns(role, table).items() if not ok} for table in tables
    }
    # A star means every column only in a SELECT list (select *, t.*), not inside count(*).
    for select in tree.find_all(exp.Select):
        for item in select.expressions:
            if isinstance(item, exp.Star):
                targets = tables
            elif isinstance(item, exp.Column) and isinstance(item.this, exp.Star):
                qualifier = item.table.lower()
                targets = [aliases[qualifier]] if qualifier in aliases else []
            else:
                continue
            for table in targets:
                if hidden.get(table):
                    cols = ", ".join(sorted(hidden[table]))
                    problems.append(
                        Problem("column", f"* would include hidden columns of {table} ({cols})")
                    )
    for col in tree.find_all(exp.Column):
        name, qualifier = col.name.lower(), col.table.lower()
        if not name or isinstance(col.this, exp.Star):
            continue
        if qualifier in aliases:
            table = aliases[qualifier]
            known = catalog.columns(role, table)
            if name in hidden[table]:
                problems.append(Problem("column", f"{table}.{name} is not available to this user"))
            elif name not in known:
                problems.append(Problem("column", f"{table} has no column {name}"))
        elif not qualifier:
            # Unqualified: refuse only when every referenced table that has it hides it.
            having = [t for t in tables if name in catalog.columns(role, t)]
            if having and all(name in hidden[t] for t in having):
                problems.append(Problem("column", f"{name} is not available to this user"))

    unique = list(dict.fromkeys(problems))
    return Verdict(not unique, unique, tables)


def check(
    sql: str,
    persona_conn: psycopg.Connection,
    role: str,
    catalog: Catalog,
    params: dict[str, Any] | None = None,
) -> Verdict:
    """Text checks, then the planner's cost estimate as the persona (nothing is executed)."""
    verdict = inspect(sql, role, catalog)
    if not verdict.ok:
        return verdict
    try:
        with persona_conn.transaction(force_rollback=True):
            plan = persona_conn.execute(f"explain (format json) {sql}", params).fetchone()[0]
    except psycopg.errors.InsufficientPrivilege as e:
        return Verdict(False, [Problem("permission", e.diag.message_primary or str(e))])
    except psycopg.Error as e:
        return Verdict(False, [Problem("invalid", e.diag.message_primary or str(e))])
    verdict.cost = float(plan[0]["Plan"]["Total Cost"])
    if verdict.cost > MAX_COST:
        verdict.ok = False
        verdict.problems.append(
            Problem("cost", f"the query is too expensive to run (estimated {verdict.cost:,.0f})")
        )
    return verdict


def run(sql: str, persona_conn: psycopg.Connection, params: dict[str, Any] | None = None) -> Result:
    """Run a checked query in a read-only transaction; at most MAX_ROWS rows come back."""
    with persona_conn.transaction(force_rollback=True), persona_conn.cursor() as cur:
        cur.execute("set transaction read only")
        cur.execute(sql, params)
        rows = cur.fetchmany(MAX_ROWS + 1)
        columns = [d.name for d in cur.description or []]
    return Result(columns, rows[:MAX_ROWS], len(rows) > MAX_ROWS)


def connect(dsn: str, role: str) -> psycopg.Connection:
    return psycopg.connect(persona_dsn(dsn, role), autocommit=True)
