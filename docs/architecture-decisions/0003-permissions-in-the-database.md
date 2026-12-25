# 0003: Permissions enforced by the database

Date: 2026-12-25. Status: accepted.

## Context

Different people may see different data: finance sees payments, a regional manager sees only
their region's sellers, nobody outside a small group sees where customers live. An instruction in
a prompt is not a control: a model can be talked round, or simply make a mistake.

## Decision

- Each persona has a PostgreSQL role with read-only access to the marts it may use.
- Columns are restricted with grants and rows with row-level security.
- Every generated query runs under the asking user's role, inside a read-only transaction with a
  statement timeout. A check before running refuses tables and columns the role cannot see, so
  the user gets a clear refusal instead of a database error.

## Consequences

- A query the model gets wrong still cannot return data the user may not see.
- The evaluation includes questions each role must be refused, and counts any leak as a failure.
- The roles and policies live in versioned SQL migrations and are tested.

## Implementation (week 2)

| Persona (login) | Can see | Cannot see |
| --- | --- | --- |
| `edi_analyst` | orders, items, reviews, sellers, products, customers by state | payments table, payment totals on orders, customer city and zip |
| `edi_finance` | everything the analyst sees, plus payments | customer city and zip |
| `edi_regional_sp` | items, sellers and products for São Paulo sellers only | orders, payments, reviews, customers, other regions |

- One login per persona (`security/roles.sql`), so a query cannot `set role` to another
  persona. Each login defaults to read-only transactions and a 10-second statement timeout; a
  session can turn read-only off, but has no right to write anyway.
- Table and column grants and row policies are dbt post-hooks (`warehouse/macros/security.sql`),
  because rebuilding a table drops them. Column grants list every column except the hidden
  ones, so a new column stays hidden until someone grants it.
- Row security on items and sellers uses `security.regions`, which maps each regional login to
  a seller state. With row security on, a role without a policy sees no rows, so analyst and
  finance get an explicit all-rows policy; a test checks they still see every row.
- `tests/integration/test_roles.py` checks every cell of the table above on each build.
- Under row security PostgreSQL will not use table statistics to estimate a non-owner's filters,
  so plans are chosen half blind: one query estimated 1 row instead of 61,000 and ran past the
  10-second limit as the analyst, against 42 ms as the owner. The marts now have indexes on their
  join keys (dbt `indexes` config), which keeps even a poor plan fast.
