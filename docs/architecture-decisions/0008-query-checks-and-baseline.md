# 0008: Safety checks on every query, and a baseline on the same tables

Date: 2026-12-25. Status: accepted.

## Context

The evaluation compares the governed system with a baseline in which the model writes SQL
itself. Model-written SQL can be unsafe (a write hidden in a WITH clause, a call to
`pg_sleep`), wasteful (a cross join of the item table with itself plans at 190 million cost
units on the full data), or aimed at data its user may not see. PostgreSQL's grants already stop
the last kind, but with a database error rather than a reason.

The plan said the baseline would see the raw tables. No persona can read them (ADR 0003), and
granting them would undo the permissions this project is about.

## Decision

- **The baseline writes SQL against the marts**, as the same persona and under the same database
  permissions, given only table and column names and types: no business definitions. The
  comparison then isolates the definitions and the compiler, which is the claim being tested.
- **Every query is checked before it runs** (`checks/sql.py`), the compiler's included:
  1. it parses as exactly one statement;
  2. it only reads: no insert, update, delete, DDL, `SELECT INTO`, `FOR UPDATE`, `SET`, `COPY`,
     even inside a WITH clause;
  3. no functions with side effects or outside access (`pg_sleep`, `set_config`,
     `pg_read_file`, `dblink`, `nextval` and others);
  4. every table is schema-qualified, in `marts`, exists, and is readable by the persona;
  5. no column the persona cannot read, named directly or through `select *`;
  6. the planner's estimate, made as the persona, is at most 5 million cost units.
- What the persona may read is asked of PostgreSQL (`has_column_privilege`), not kept in a second
  list that could drift from the grants.
- **Running** happens in a read-only transaction as the persona, with the role's 10-second
  limit, and returns at most 1,000 rows with a flag when more existed.

## Consequences

- A refusal comes with a reason the model or a person can act on ("marts.fct_orders.payments_value
  is not available to this user", "name the schema of fct_orders").
- The checks are not the security boundary. They are tested to refuse unsafe queries, and the
  database is tested separately to refuse the same things if a check were missed.
- Every gold semantic query in the evaluation passes the checks as its persona; the most
  expensive plans at about 18,000 cost units on the full data, well under the limit.
- Unqualified columns are refused only when every table that has them hides them; ambiguous
  cases are left to the database.
